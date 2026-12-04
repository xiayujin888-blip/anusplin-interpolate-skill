"""Raster/vector preparation and export operations for the ANUSPLIN workflow."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import fiona
import numpy as np
import pandas as pd
import rasterio
from pyproj import CRS, Transformer
from rasterio.features import geometry_mask
from rasterio.transform import from_origin, xy
from rasterio.warp import Resampling, reproject, transform_bounds
from shapely.geometry import mapping, shape
from shapely import contains_xy, intersects_xy
from shapely.ops import transform as transform_geometry, unary_union

from config_builder import build_configs, write_dat


def choose_knot_count(record_count: int, profile: str, requested: int | None = None) -> int:
    if requested is not None:
        if requested < 1:
            raise ValueError("max_knots must be positive")
        return min(record_count, requested)
    if record_count <= 500:
        return record_count
    ratios = {"fast": (0.20, 800), "balanced": (1 / 3, 1500), "quality": (0.50, 2500)}
    ratio, ceiling = ratios[profile]
    return min(record_count, ceiling, max(100, round(record_count * ratio)))


def surface_units_code(variable_type: str) -> int:
    return 7 if variable_type == "precipitation" else 0


def safe_name(value: str) -> str:
    result = re.sub(r"[^a-zA-Z0-9._-]+", "-", value.strip()).strip("-.")
    return result or "layer"


def discover_layers(inputs: list[str]) -> list[dict]:
    paths: list[Path] = []
    for item in inputs:
        path = Path(item)
        if path.is_dir():
            paths.extend(sorted(path.glob("*.tif")))
            paths.extend(sorted(path.glob("*.tiff")))
        elif path.is_file():
            paths.append(path)
        else:
            raise FileNotFoundError(f"Raster input not found: {path}")
    paths = list(dict.fromkeys(path.resolve() for path in paths))
    if not paths:
        raise ValueError("No .tif or .tiff inputs found")
    layers: list[dict] = []
    used: set[str] = set()
    for path in paths:
        with rasterio.open(path) as src:
            if src.crs is None:
                raise ValueError(f"Raster has no CRS: {path}")
            for band in range(1, src.count + 1):
                description = src.descriptions[band - 1]
                base = description or (path.stem if src.count == 1 else f"{path.stem}_{band:03d}")
                name = safe_name(base)
                if name in used:
                    name = safe_name(f"{path.stem}_{band:03d}")
                if name in used:
                    raise ValueError(f"Duplicate layer name: {name}")
                used.add(name)
                layers.append({"name": name, "raster": str(path), "band": band})
    return layers


def read_boundary(path: str, target_crs: CRS):
    with fiona.open(path) as src:
        if not src.crs_wkt and not src.crs:
            raise ValueError(f"Boundary has no CRS: {path}")
        source_crs = CRS.from_user_input(src.crs_wkt or src.crs)
        geometries = [shape(feature["geometry"]) for feature in src if feature["geometry"]]
    if not geometries:
        raise ValueError("Boundary contains no geometries")
    combined = unary_union(geometries)
    if source_crs != target_crs:
        transformer = Transformer.from_crs(source_crs, target_crs, always_xy=True)
        combined = transform_geometry(transformer.transform, combined)
    if combined.is_empty or not combined.is_valid:
        combined = combined.buffer(0)
    return combined


def choose_target_crs(first_raster: str, unit: str, requested: str | None) -> CRS:
    with rasterio.open(first_raster) as src:
        source = CRS.from_user_input(src.crs)
    if requested:
        target = CRS.from_user_input(requested)
    elif unit == "deg":
        target = CRS.from_epsg(4326)
    elif source.is_projected:
        target = source
    else:
        raise ValueError("Metre resolution with a geographic input requires --target-crs")
    if unit == "deg" and not target.is_geographic:
        raise ValueError("A degree resolution requires a geographic target CRS")
    if unit == "m" and not target.is_projected:
        raise ValueError("A metre resolution requires a projected target CRS")
    return target


def aligned_grid(bounds, resolution: float):
    xmin, ymin, xmax, ymax = bounds
    left = math.floor(xmin / resolution) * resolution
    bottom = math.floor(ymin / resolution) * resolution
    right = math.ceil(xmax / resolution) * resolution
    top = math.ceil(ymax / resolution) * resolution
    width = int(round((right - left) / resolution))
    height = int(round((top - bottom) / resolution))
    return (left, bottom, right, top), from_origin(left, top, resolution, resolution), width, height


def inspect_inputs(inputs, dem, boundary, resolution, unit, target_crs=None) -> dict:
    layers = discover_layers(inputs)
    target = choose_target_crs(layers[0]["raster"], unit, target_crs)
    polygon = read_boundary(boundary, target)
    bounds, _, width, height = aligned_grid(polygon.bounds, resolution)
    with rasterio.open(dem) as src:
        if src.crs is None:
            raise ValueError("DEM has no CRS")
        dem_bounds = transform_bounds(src.crs, target.to_wkt(), *src.bounds, densify_pts=21)
    overlap = not (dem_bounds[2] <= bounds[0] or dem_bounds[0] >= bounds[2] or dem_bounds[3] <= bounds[1] or dem_bounds[1] >= bounds[3])
    if not overlap:
        raise ValueError("DEM does not overlap the target boundary")
    return {
        "source_type": "raster",
        "layers": layers,
        "layer_count": len(layers),
        "dem": str(Path(dem).resolve()),
        "boundary": str(Path(boundary).resolve()),
        "target_crs": target.to_string(),
        "target_crs_wkt": target.to_wkt(),
        "resolution": resolution,
        "resolution_unit": unit,
        "bounds": list(bounds),
        "width": width,
        "height": height,
        "target_cells": width * height,
    }


def read_point_table(path: str) -> pd.DataFrame:
    source = Path(path)
    suffix = source.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(source)
    if suffix in (".tsv", ".txt"):
        return pd.read_csv(source, sep=None, engine="python")
    if suffix in (".xlsx", ".xlsm"):
        return pd.read_excel(source, engine="openpyxl")
    if suffix == ".xls":
        return pd.read_excel(source, engine="xlrd")
    raise ValueError("Point tables must be CSV, TSV/TXT, XLSX/XLSM, or XLS")


def _match_column(columns, requested: str | None, aliases: tuple[str, ...], label: str,
                  required: bool = True) -> str | None:
    lookup = {str(item).strip().lower(): str(item) for item in columns}
    if requested:
        key = requested.strip().lower()
        if key not in lookup:
            raise ValueError(f"{label} column not found: {requested}")
        return lookup[key]
    for alias in aliases:
        if alias in lookup:
            return lookup[alias]
    if required:
        raise ValueError(f"Cannot identify {label} column; specify it explicitly")
    return None


def inspect_point_inputs(points: str, dem: str, boundary: str, resolution: float, unit: str,
                         points_crs: str, target_crs: str | None = None, x_column: str | None = None,
                         y_column: str | None = None, elevation_column: str | None = None,
                         value_columns: list[str] | None = None) -> dict:
    frame = read_point_table(points)
    if frame.empty:
        raise ValueError("Point table is empty")
    xcol = _match_column(frame.columns, x_column, ("x", "lon", "longitude", "经度"), "X/longitude")
    ycol = _match_column(frame.columns, y_column, ("y", "lat", "latitude", "纬度"), "Y/latitude")
    zcol = _match_column(frame.columns, elevation_column,
                         ("elev", "elevation", "height", "altitude", "高程", "海拔"),
                         "elevation", required=False)
    excluded = {xcol, ycol, zcol, None}
    if value_columns:
        values = [_match_column(frame.columns, item, (), "value") for item in value_columns]
    else:
        id_aliases = {"id", "site", "station", "station_id", "站号", "编号"}
        values = [str(col) for col in frame.columns if col not in excluded and str(col).strip().lower() not in id_aliases
                  and pd.to_numeric(frame[col], errors="coerce").notna().any()]
    if not values:
        raise ValueError("No numeric value columns found; specify --value-column")
    point_crs_obj = CRS.from_user_input(points_crs)
    if target_crs:
        target = CRS.from_user_input(target_crs)
    elif unit == "deg":
        target = CRS.from_epsg(4326)
    elif point_crs_obj.is_projected:
        target = point_crs_obj
    else:
        raise ValueError("Metre resolution with geographic points requires --target-crs")
    if unit == "deg" and not target.is_geographic:
        raise ValueError("A degree resolution requires a geographic target CRS")
    if unit == "m" and not target.is_projected:
        raise ValueError("A metre resolution requires a projected target CRS")
    polygon = read_boundary(boundary, target)
    bounds, _, width, height = aligned_grid(polygon.bounds, resolution)
    with rasterio.open(dem) as src:
        if src.crs is None:
            raise ValueError("DEM has no CRS")
    layers = [{"name": safe_name(item), "value_column": item} for item in values]
    if len({layer["name"] for layer in layers}) != len(layers):
        raise ValueError("Value column names are not unique after filename normalization")
    return {
        "source_type": "points", "points": str(Path(points).resolve()), "points_crs": point_crs_obj.to_wkt(),
        "x_column": xcol, "y_column": ycol, "elevation_column": zcol, "layers": layers,
        "layer_count": len(layers), "source_rows": len(frame), "dem": str(Path(dem).resolve()),
        "boundary": str(Path(boundary).resolve()), "target_crs": target.to_string(),
        "target_crs_wkt": target.to_wkt(), "resolution": resolution, "resolution_unit": unit,
        "bounds": list(bounds), "width": width, "height": height, "target_cells": width * height,
    }


def _thin_valid(valid_rc: np.ndarray, rows: int, cols: int, max_points: int | None) -> np.ndarray:
    if not max_points or len(valid_rc) <= max_points:
        return valid_rc
    target_rows = max(1, round(math.sqrt(max_points * rows / cols)))
    target_cols = max(1, max_points // target_rows)
    rb = np.minimum(target_rows - 1, valid_rc[:, 0] * target_rows // rows)
    cb = np.minimum(target_cols - 1, valid_rc[:, 1] * target_cols // cols)
    bins = rb * target_cols + cb
    chosen = []
    for bin_id in np.unique(bins):
        members = np.flatnonzero(bins == bin_id)
        centre_r = (bin_id // target_cols + 0.5) * rows / target_rows
        centre_c = (bin_id % target_cols + 0.5) * cols / target_cols
        distances = (valid_rc[members, 0] - centre_r) ** 2 + (valid_rc[members, 1] - centre_c) ** 2
        chosen.append(members[int(np.argmin(distances))])
    chosen_array = np.array(chosen, dtype=int)
    if len(chosen_array) < max_points:
        remainder = np.setdiff1d(np.arange(len(valid_rc)), chosen_array, assume_unique=False)
        needed = min(max_points - len(chosen_array), len(remainder))
        if needed:
            positions = np.linspace(0, len(remainder) - 1, needed, dtype=int)
            chosen_array = np.concatenate([chosen_array, remainder[positions]])
    return valid_rc[np.sort(chosen_array[:max_points])]


def create_target_dem(manifest: dict, output: Path) -> dict:
    height, width = manifest["height"], manifest["width"]
    left, bottom, right, top = manifest["bounds"]
    resolution = manifest["resolution"]
    transform = from_origin(left, top, resolution, resolution)
    target_crs = CRS.from_wkt(manifest["target_crs_wkt"])
    polygon = read_boundary(manifest["boundary"], target_crs)
    destination = np.full((height, width), -9999.0, dtype="float32")
    with rasterio.open(manifest["dem"]) as src:
        reproject(
            source=rasterio.band(src, 1), destination=destination,
            src_transform=src.transform, src_crs=src.crs,
            dst_transform=transform, dst_crs=target_crs.to_wkt(),
            src_nodata=src.nodata, dst_nodata=-9999.0, resampling=Resampling.bilinear,
        )
    inside = geometry_mask([mapping(polygon)], out_shape=(height, width), transform=transform, invert=True)
    destination[~inside] = -9999.0
    with output.open("w", encoding="ascii", newline="\n") as handle:
        handle.write(f"ncols         {width}\n")
        handle.write(f"nrows         {height}\n")
        handle.write(f"xllcorner     {left}\n")
        handle.write(f"yllcorner     {bottom}\n")
        handle.write(f"cellsize      {resolution}\n")
        handle.write("NODATA_value  -9999\n")
        np.savetxt(handle, destination, fmt="%.3f")
    valid = destination[destination != -9999.0]
    if not len(valid):
        raise ValueError("DEM has no valid cells inside the boundary")
    return {"min": float(valid.min()), "max": float(valid.max()), "valid_cells": int(len(valid))}


def prepare_point_workspace(manifest: dict, workspace: Path, profile: str = "balanced",
                            min_points: int = 30, max_knots: int | None = None,
                            variable_type: str = "generic") -> dict:
    workspace.mkdir(parents=True, exist_ok=True)
    jobs_root = workspace / "jobs"
    jobs_root.mkdir(exist_ok=True)
    dem_path = workspace / "target_dem.dem"
    dem_stats = create_target_dem(manifest, dem_path)
    frame = read_point_table(manifest["points"])
    x = pd.to_numeric(frame[manifest["x_column"]], errors="coerce").to_numpy(float)
    y = pd.to_numeric(frame[manifest["y_column"]], errors="coerce").to_numpy(float)
    point_crs = CRS.from_wkt(manifest["points_crs"])
    target_crs = CRS.from_wkt(manifest["target_crs_wkt"])
    if point_crs != target_crs:
        x, y = Transformer.from_crs(point_crs, target_crs, always_xy=True).transform(x, y)
        x, y = np.asarray(x), np.asarray(y)
    polygon = read_boundary(manifest["boundary"], target_crs)
    coordinate_valid = np.isfinite(x) & np.isfinite(y)
    coordinate_valid &= contains_xy(polygon, x, y) | intersects_xy(polygon.boundary, x, y)
    if manifest["elevation_column"]:
        elevation = pd.to_numeric(frame[manifest["elevation_column"]], errors="coerce").to_numpy(float)
        elevation_source = "table"
    else:
        with rasterio.open(manifest["dem"]) as dem_src:
            dem_x, dem_y = x, y
            if CRS.from_user_input(dem_src.crs) != target_crs:
                dem_x, dem_y = Transformer.from_crs(target_crs, dem_src.crs, always_xy=True).transform(x, y)
            elevation = np.array([sample[0] for sample in dem_src.sample(zip(dem_x, dem_y), masked=True)], dtype=float)
            if dem_src.nodata is not None:
                elevation[np.isclose(elevation, dem_src.nodata)] = np.nan
        elevation_source = "dem"
    base_valid = coordinate_valid & np.isfinite(elevation)
    job_reports = []
    for layer in manifest["layers"]:
        values = pd.to_numeric(frame[layer["value_column"]], errors="coerce").to_numpy(float)
        keep = base_valid & np.isfinite(values)
        clean = pd.DataFrame({"x": x[keep], "y": y[keep], "elevation": elevation[keep], "value": values[keep]})
        before_duplicates = len(clean)
        clean = clean.groupby(["x", "y"], as_index=False).agg(elevation=("elevation", "mean"), value=("value", "mean"))
        clean = clean.sort_values(["y", "x"], kind="stable")
        record_count = len(clean)
        if record_count < min_points:
            raise ValueError(f"Value column {layer['value_column']} has only {record_count} usable unique points")
        knot_count = choose_knot_count(record_count, profile, max_knots)
        job_dir = jobs_root / layer["name"]
        job_dir.mkdir(exist_ok=True)
        records = clean[["x", "y", "elevation", "value"]].itertuples(index=False, name=None)
        dat_path = job_dir / "input.dat"
        written = write_dat(dat_path, records, target_crs.is_projected)
        zmin = math.floor(float(clean["elevation"].min()) - 1)
        zmax = math.ceil(float(clean["elevation"].max()) + 1)
        build_configs(job_dir, dat_path, dem_path, tuple(manifest["bounds"]), (zmin, zmax),
                      manifest["resolution"], written, knot_count, target_crs.is_projected,
                      surface_units_code(variable_type))
        job_reports.append({
            **layer, "source_nonmissing_points": int(before_duplicates), "duplicate_points_merged": int(before_duplicates - written),
            "record_count": written, "knot_count": knot_count, "work_dir": str(job_dir.resolve()),
        })
    result = {**manifest, "profile": profile, "max_knots": max_knots, "variable_type": variable_type,
              "elevation_source": elevation_source,
              "rejected_coordinates_or_elevation": int((~base_valid).sum()), "dem_stats": dem_stats, "jobs": job_reports}
    (workspace / "manifest.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def prepare_workspace(manifest: dict, workspace: Path, max_points: int | None, min_points: int = 100,
                      profile: str = "balanced", max_knots: int | None = None,
                      variable_type: str = "generic") -> dict:
    workspace.mkdir(parents=True, exist_ok=True)
    jobs_root = workspace / "jobs"
    jobs_root.mkdir(exist_ok=True)
    dem_path = workspace / "target_dem.dem"
    dem_stats = create_target_dem(manifest, dem_path)
    target_crs = CRS.from_wkt(manifest["target_crs_wkt"])
    target_polygon = read_boundary(manifest["boundary"], target_crs)
    job_reports = []
    for layer in manifest["layers"]:
        job_dir = jobs_root / layer["name"]
        job_dir.mkdir(exist_ok=True)
        with rasterio.open(layer["raster"]) as src:
            source_polygon = target_polygon
            if CRS.from_user_input(src.crs) != target_crs:
                transformer = Transformer.from_crs(target_crs, src.crs, always_xy=True)
                source_polygon = transform_geometry(transformer.transform, target_polygon)
            values = src.read(layer["band"], masked=True)
            inside = geometry_mask([mapping(source_polygon)], out_shape=values.shape, transform=src.transform, invert=True)
            valid = inside & ~np.ma.getmaskarray(values) & np.isfinite(np.asarray(values))
            valid_rc = np.argwhere(valid)
            original_valid = len(valid_rc)
            valid_rc = _thin_valid(valid_rc, src.height, src.width, max_points)
            xs, ys = xy(src.transform, valid_rc[:, 0], valid_rc[:, 1], offset="center")
            source_crs = CRS.from_user_input(src.crs)
            if source_crs != target_crs:
                xs, ys = Transformer.from_crs(source_crs, target_crs, always_xy=True).transform(xs, ys)
            source_values = np.asarray(values)[valid_rc[:, 0], valid_rc[:, 1]].astype(float)
        with rasterio.open(manifest["dem"]) as dem_src:
            dem_xy = (xs, ys)
            if CRS.from_user_input(dem_src.crs) != target_crs:
                dem_xy = Transformer.from_crs(target_crs, dem_src.crs, always_xy=True).transform(xs, ys)
            elevations = np.array([item[0] for item in dem_src.sample(zip(*dem_xy), masked=True)], dtype=float)
            dem_bad = ~np.isfinite(elevations)
            if dem_src.nodata is not None:
                dem_bad |= np.isclose(elevations, dem_src.nodata)
        keep = ~dem_bad
        records = zip(np.asarray(xs)[keep], np.asarray(ys)[keep], elevations[keep], source_values[keep])
        dat_path = job_dir / "input.dat"
        record_count = write_dat(dat_path, records, target_crs.is_projected)
        if record_count < min_points:
            raise ValueError(f"Layer {layer['name']} has only {record_count} usable points")
        knot_count = choose_knot_count(record_count, profile, max_knots)
        zmin = math.floor(float(elevations[keep].min()) - 1)
        zmax = math.ceil(float(elevations[keep].max()) + 1)
        build_configs(job_dir, dat_path, dem_path, tuple(manifest["bounds"]), (zmin, zmax),
                      manifest["resolution"], record_count, knot_count, target_crs.is_projected,
                      surface_units_code(variable_type))
        job_reports.append({
            **layer, "source_valid_points": int(original_valid), "selected_before_dem": int(len(valid_rc)),
            "record_count": record_count, "knot_count": knot_count, "rejected_dem": int(dem_bad.sum()),
            "work_dir": str(job_dir.resolve()),
        })
    result = {**manifest, "profile": profile, "max_points": max_points, "max_knots": max_knots,
              "variable_type": variable_type,
              "dem_stats": dem_stats, "jobs": job_reports}
    (workspace / "manifest.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def export_workspace(workspace: Path, variable_type: str | None = None) -> dict:
    manifest = json.loads((workspace / "manifest.json").read_text(encoding="utf-8"))
    variable_type = variable_type or manifest.get("variable_type", "generic")
    output_dir = workspace / "outputs"
    output_dir.mkdir(exist_ok=True)
    transform = from_origin(manifest["bounds"][0], manifest["bounds"][3], manifest["resolution"], manifest["resolution"])
    target_crs = CRS.from_wkt(manifest["target_crs_wkt"])
    polygon = read_boundary(manifest["boundary"], target_crs)
    inside = geometry_mask([mapping(polygon)], out_shape=(manifest["height"], manifest["width"]), transform=transform, invert=True)
    outputs = []
    for job in manifest["jobs"]:
        grd = Path(job["work_dir"]) / "result.grd"
        if not grd.is_file():
            raise FileNotFoundError(f"Missing interpolation result: {grd}")
        with rasterio.open(grd) as src:
            data = src.read(1).astype("float32")
        if data.shape != inside.shape:
            raise ValueError(f"Unexpected result shape for {job['name']}: {data.shape} != {inside.shape}")
        data[~inside] = -9999.0
        if variable_type == "precipitation":
            data[(data != -9999.0) & (data < 0)] = 0
        output = output_dir / f"{job['name']}.tif"
        with rasterio.open(output, "w", driver="GTiff", width=manifest["width"], height=manifest["height"],
                           count=1, dtype="float32", crs=target_crs.to_wkt(), transform=transform,
                           nodata=-9999.0, compress="deflate", tiled=True) as dst:
            dst.write(data, 1)
            dst.set_band_description(1, job["name"])
        finite = data[data != -9999.0]
        outputs.append({"layer": job["name"], "path": str(output.resolve()), "min": float(finite.min()),
                        "max": float(finite.max()), "mean": float(finite.mean())})
    report = {"status": "completed", "variable_type": variable_type, "outputs": outputs}
    (workspace / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report

