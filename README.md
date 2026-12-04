# ANUSPLIN Interpolation Skill

A beginner-friendly Codex skill that automates raster or point-table interpolation with the licensed Windows release of ANUSPLIN 4.36.

The skill prepares fixed-width ANUSPLIN input files, selects runtime-aware knots, runs `SELNOT → SPLINB → LAPGRD`, masks results to a polygon boundary, and exports GeoTIFF outputs with resumable execution and structured reports.

## Features

- Single-band rasters, multiple single-band rasters, and multiband GeoTIFFs
- CSV, TSV/TXT, XLSX/XLSM, and legacy XLS point tables
- Automatic coordinate, elevation, and value-column recognition
- DEM elevation sampling when point elevations are absent
- Degree- and metre-based target resolutions
- Fast, balanced, and quality runtime profiles
- Precipitation, temperature, and generic continuous-variable handling
- Automatic discovery and per-user configuration of a licensed ANUSPLIN 4.36 installation
- Resume markers, per-stage logs, and output validation

## Important licensing notice

ANUSPLIN executables are **not included** in this repository. ANUSPLIN is licensed software distributed by the Australian National University. Users must obtain and use their own lawful copy.

The skill checks for `selnot.exe`, `splinb.exe`, and `lapgrd.exe`. It can discover a nearby `anusplin_program` folder or remember a folder selected once by the user. It never copies the executables into the skill.

## Repository layout

```text
anusplin-interpolate/
├── SKILL.md
├── agents/openai.yaml
├── references/
└── scripts/
```

## Requirements

- Windows
- Python 3.10 or newer
- A lawful ANUSPLIN 4.36 installation
- Python dependencies listed in `anusplin-interpolate/scripts/requirements.txt`

Install the Python dependencies:

```powershell
python -m pip install -r anusplin-interpolate/scripts/requirements.txt
```

Check dependencies and locate ANUSPLIN:

```powershell
python anusplin-interpolate/scripts/anusplin_cli.py doctor
```

If ANUSPLIN is not found automatically, save its location once:

```powershell
python anusplin-interpolate/scripts/anusplin_cli.py configure-program `
  --program-dir "D:\path\to\anusplin_program"
```

## Typical Codex request

> Use the ANUSPLIN interpolation skill to interpolate `precip.tif` to `0.01deg` with `dem.tif` and `china.shp`. Treat the variable as precipitation and use the balanced profile.

For point data:

> Interpolate the precipitation columns in `stations.xlsx` to `1km`, sample missing elevations from `dem.tif`, and mask the result with `boundary.shp`.

## Runtime profiles

| Profile | Raster-derived pseudo-observations | Default knots |
|---|---:|---:|
| Fast | Up to 2,000 | 20%, capped at 800 |
| Balanced | Up to 4,500 | One third, capped at 1,500 |
| Quality | All valid cells | 50%, capped at 2,500 |

Real point observations are retained by default. Runtime is controlled primarily through the knot count rather than deleting observations.

## Validation status

The workflow has been tested with synthetic raster and point inputs, degree and metre target grids, legacy XLS and XLSX files, duplicate-point handling, resume behavior, GeoTIFF export, and a real small end-to-end run using the supplied ANUSPLIN 4.36 `selnot.exe`, `splinb.exe`, and `lapgrd.exe` programs.

Large production datasets still require scientific validation for the chosen point and knot budgets.

## License

The original code and skill instructions in this repository are licensed under the MIT License. ANUSPLIN itself is not covered by this license and is not redistributed here.


