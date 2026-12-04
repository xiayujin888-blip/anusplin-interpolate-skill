"""Small self-contained smoke test; does not run the real ANUSPLIN executables."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import fiona
import numpy as np
import pandas as pd
import rasterio
from fiona.crs import CRS as FionaCRS
from rasterio.transform import from_origin

from anusplin_runner import Stage, run_job, run_stage
from program_locator import locate_program_dir, save_program_dir
from spatial_ops import choose_knot_count, export_workspace, inspect_inputs, inspect_point_inputs, prepare_point_workspace, prepare_workspace, read_point_table


def write_raster(path: Path, data: np.ndarray, crs="EPSG:4326") -> None:
    if data.ndim == 2:
        data = data[np.newaxis, ...]
    with rasterio.open(path, "w", driver="GTiff", width=data.shape[2], height=data.shape[1],
                       count=data.shape[0], dtype="float32", crs=crs,
                       transform=from_origin(100, 40, 0.25, 0.25), nodata=-9999.0) as dst:
        dst.write(data.astype("float32"))
        for band in range(1, data.shape[0] + 1):
            dst.set_band_description(band, f"band-{band}")


def main() -> None:
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        rows, cols = np.indices((20, 20))
        multiband = np.stack([rows + cols, rows * 2 - cols]).astype("float32")
        dem = (100 + rows * 10 + cols).astype("float32")
        raster_path, dem_path = root / "climate.tif", root / "dem.tif"
        write_raster(raster_path, multiband)
        write_raster(dem_path, dem)
        single_a, single_b = root / "single-a.tif", root / "single-b.tif"
        write_raster(single_a, multiband[0])
        write_raster(single_b, multiband[1])
        shp = root / "boundary.shp"
        schema = {"geometry": "Polygon", "properties": {"id": "int"}}
        coordinates = [[(100.5, 35.5), (104.5, 35.5), (104.5, 39.5), (100.5, 39.5), (100.5, 35.5)]]
        with fiona.open(shp, "w", driver="ESRI Shapefile", schema=schema, crs=FionaCRS.from_epsg(4326)) as dst:
            dst.write({"geometry": {"type": "Polygon", "coordinates": coordinates}, "properties": {"id": 1}})

        manifest = inspect_inputs([str(raster_path)], str(dem_path), str(shp), 0.5, "deg")
        assert manifest["layer_count"] == 2
        singles = inspect_inputs([str(single_a), str(single_b)], str(dem_path), str(shp), 0.5, "deg")
        assert singles["layer_count"] == 2
        point_table = root / "points.csv"
        point_rows = []
        for row in range(2, 18, 2):
            for col in range(2, 18, 2):
                point_rows.append({"longitude": 100 + (col + 0.5) * 0.25, "latitude": 40 - (row + 0.5) * 0.25,
                                   "rain": float(row + col), "temperature": float(row - col)})
        pd.DataFrame(point_rows + [point_rows[0]]).to_csv(point_table, index=False)
        point_xlsx = root / "points.xlsx"
        pd.DataFrame(point_rows).to_excel(point_xlsx, index=False)
        assert read_point_table(str(point_xlsx)).shape[0] == len(point_rows)
        point_manifest = inspect_point_inputs(str(point_table), str(dem_path), str(shp), 0.5, "deg", "EPSG:4326")
        point_prepared = prepare_point_workspace(point_manifest, root / "point-job", "balanced", min_points=10)
        assert point_prepared["elevation_source"] == "dem"
        assert len(point_prepared["jobs"]) == 2
        assert all(job["duplicate_points_merged"] == 1 for job in point_prepared["jobs"])
        assert choose_knot_count(4535, "fast") == 800
        assert choose_knot_count(4535, "balanced") == 1500
        assert choose_knot_count(4535, "quality") == 2268
        workspace = root / "job"
        prepared = prepare_workspace(manifest, workspace, max_points=50, min_points=10, profile="fast",
                                     variable_type="precipitation")
        assert len(prepared["jobs"]) == 2
        assert all(10 <= job["record_count"] <= 50 for job in prepared["jobs"])
        assert all((Path(job["work_dir"]) / "3.conf").is_file() for job in prepared["jobs"])

        program_dir = os.environ.get("ANUSPLIN_PROGRAM_DIR")
        if program_dir:
            saved_env = os.environ.pop("ANUSPLIN_PROGRAM_DIR")
            locator_config = root / "locator" / "config.json"
            saved = save_program_dir(program_dir, locator_config)
            located = locate_program_dir(config_path=locator_config, search_root=root)
            assert located["source"] == "saved_config"
            assert Path(saved["program_dir"]) == Path(located["program_dir"])
            os.environ["ANUSPLIN_PROGRAM_DIR"] = saved_env
            actual = run_job(Path(prepared["jobs"][0]["work_dir"]), Path(program_dir), resume=False)
            assert [item["stage"] for item in actual] == ["selnot", "splinb", "lapgrd"]

        for job in prepared["jobs"]:
            output = Path(job["work_dir"]) / "result.grd"
            values = np.ones((manifest["height"], manifest["width"]), dtype="float32")
            values[0, 0] = -2
            with rasterio.open(output, "w", driver="AAIGrid", width=manifest["width"], height=manifest["height"],
                               count=1, dtype="float32", crs=manifest["target_crs_wkt"],
                               transform=from_origin(manifest["bounds"][0], manifest["bounds"][3], 0.5, 0.5),
                               nodata=-9999.0) as dst:
                dst.write(values, 1)
        exported = export_workspace(workspace, "precipitation")
        assert len(exported["outputs"]) == 2
        assert all(Path(item["path"]).is_file() for item in exported["outputs"])

        metric = inspect_inputs([str(raster_path)], str(dem_path), str(shp), 10000, "m", "EPSG:3857")
        assert metric["target_cells"] > 0

        runner_dir = root / "runner"
        runner_dir.mkdir()
        (runner_dir / "mock.conf").write_text("open('mock.out','w').write('ok')\n", encoding="ascii")
        stage = Stage("mock", Path(sys.executable).name, "mock.conf", ("mock.out",))
        first = run_stage(stage, runner_dir, Path(sys.executable).parent, resume=True)
        second = run_stage(stage, runner_dir, Path(sys.executable).parent, resume=True)
        assert first["status"] == "completed" and second["status"] == "skipped"
        print(json.dumps({"status": "ok", "layers": 2, "point_layers": 2,
                          "prepared_points": [j["record_count"] for j in prepared["jobs"]],
                          "degree_cells": manifest["target_cells"], "metric_cells": metric["target_cells"]}, indent=2))


if __name__ == "__main__":
    main()

