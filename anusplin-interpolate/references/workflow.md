# Workflow and input contract

## Purpose

The skill turns raster cell values into pseudo-observations, fits an ANUSPLIN thin-plate smoothing spline, evaluates it on a DEM-backed target grid, masks the result to a polygon boundary, and writes GeoTIFF output.

This is interpolation or statistical downscaling of an existing raster. A smaller output cell does not add independent observations.

## Layer discovery

- A multiband raster creates one job per band.
- Multiple single-band rasters create one job per file.
- Layer names must be stable and unique. Prefer band descriptions; otherwise use the file stem and a three-digit band number.
- Process layers sequentially by default because a single ANUSPLIN fit may be expensive. Explicit parallel execution must use isolated directories and a conservative worker count.

## Point tables

- Accept CSV, TSV/TXT, XLSX/XLSM, and legacy XLS.
- Recognize `x/lon/longitude/经度`, `y/lat/latitude/纬度`, and common elevation aliases case-insensitively.
- Treat explicitly selected value columns as separate output layers. Otherwise use remaining numeric columns, excluding common ID fields.
- Require the point CRS, defaulting to EPSG:4326 only for clearly longitude/latitude-shaped inputs.
- Sample elevation from the DEM when the table has no elevation column.
- Remove invalid coordinates, points outside the boundary, missing values, and missing DEM elevations. Merge duplicate coordinates by mean and report every rejection.
- Retain real observations by default; use knot reduction, not observation deletion, as the first runtime control.

## Coordinate rules

- `deg` output uses a geographic target CRS, normally EPSG:4326.
- `m` output uses a projected target CRS. Reuse the input CRS only when it is projected; otherwise require `target_crs`.
- Reproject the boundary, source-cell centres, and DEM sampling coordinates explicitly.
- Build the target grid from the boundary bounds aligned outward to the requested resolution.

## Point selection

For raster-derived pseudo-observations, use deterministic spatially balanced selection rather than an unseeded random sample. Select across both raster axes, remove source NoData and missing DEM values, then fill under-represented cells from a deterministic secondary sequence when needed.

Always record:

- total source cells;
- valid source cells;
- requested maximum;
- selected count;
- selection algorithm and seed, if any;
- rejected counts by reason.

## Result rules

- `generic`: preserve finite predictions without range clamping.
- `precipitation`: clamp finite negative predictions to zero.
- `temperature`: preserve negative predictions.
- A future variable profile may define physically justified lower/upper bounds, but never guess them from the filename alone.

