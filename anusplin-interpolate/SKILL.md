---
name: anusplin-interpolate
description: Automate ANUSPLIN 4.36 interpolation from CSV/XLS/XLSX point tables, one or more single-band rasters, or a multiband raster together with a DEM, target resolution in degrees or metres, and polygon boundary. Use when Codex needs a beginner-friendly end-to-end SELNOT/SPLINB/LAPGRD workflow, automatic point/value/elevation field handling, fixed-width DAT generation, runtime-aware knot selection, resumable execution, masked GeoTIFF output, or ANUSPLIN diagnostics.
---

# ANUSPLIN Interpolation

Use the deterministic scripts in `scripts/`; do not reconstruct configuration files by hand.

## Required inputs

Collect either a raster source or a point-table source:

- one multiband GeoTIFF, one single-band GeoTIFF, or a directory/list of single-band GeoTIFFs; or
- one CSV, TSV/TXT, XLSX/XLSM, or XLS point table with coordinates and one or more value columns;
- a DEM covering the interpolation boundary;
- a polygon boundary dataset;
- a target resolution such as `0.01deg` or `1000m`;
- an output directory.

For a point table, automatically recognize common X/longitude, Y/latitude, elevation, and value fields. Ask only for fields that cannot be identified reliably. If elevation is absent, sample it from the DEM. Merge duplicate coordinates by averaging each value column and report the count. Preserve real observation points by default; do not thin them merely to improve runtime.

Ask for `target_crs` when metre resolution is requested and the source is geographic. Never silently infer a national projection. Default `variable_type` to `generic`; use `precipitation` only when the user confirms that negative predictions must be clamped to zero.

## Workflow

1. Run `python scripts/anusplin_cli.py inspect ...` to validate spatial inputs and create a job manifest.
2. Review the reported CRS, layer count, target grid, valid candidate counts, and chosen point counts.
3. Run `python scripts/anusplin_cli.py prepare ...` to generate one fixed-width DAT and three legacy 4.36 configuration files per layer.
4. Run `python scripts/anusplin_cli.py find-program` to locate ANUSPLIN automatically. If it is not found, ask the user to select the licensed folder once and run `configure-program --program-dir <folder>`; never ask the user to edit source code.
5. Run `python scripts/anusplin_cli.py run --workspace <job-dir> --resume`. Reuse the saved program location automatically.
6. Run `python scripts/anusplin_cli.py export --workspace <job-dir>` to convert, mask, constrain, and stack results.
7. Read `report.json` and the per-layer logs before reporting success.

Do not rerun completed layers unless the user requests `--force`. A full run can take hours per layer.

## Point selection

Use an explicit runtime profile. For raster-derived pseudo-observations, `fast` caps at 2000 points, `balanced` caps at 4500 points and is the default, and `quality` retains all valid points. For real point tables, retain all valid unique observations unless the user explicitly requests otherwise.

Choose knots separately from observations: keep all knots for at most 500 records; otherwise use about 20% up to 800 for `fast`, one-third up to 1500 for `balanced`, or half up to 2500 for `quality`. Let `--max-knots` override this rule. Record observation and knot counts separately.

For a finer source grid that would make runtime impractical, recommend sensitivity testing on a representative layer with at least three point budgets and independent holdout validation. Do not equate a finer output cell size with higher observational accuracy.

## Safety and validation

- Keep every layer in its own working directory because ANUSPLIN uses many fixed auxiliary filenames.
- Use only the supplied, locally available ANUSPLIN 4.36 executables. Capture exit codes and separate logs for `selnot`, `splinb`, and `lapgrd`.
- Resolve the program directory in this order: explicit argument, `ANUSPLIN_PROGRAM_DIR`, saved per-user configuration, then bounded nearby-directory search. Validate `selnot.exe`, `splinb.exe`, and `lapgrd.exe` before running.
- Save only the local path and detected version. Do not copy or redistribute licensed ANUSPLIN executables inside the skill.
- Verify that each expected output exists and is non-empty before marking a stage complete.
- Reject missing CRS, non-overlapping DEM/boundary coverage, invalid resolution units, duplicate layer names, and too few valid points.
- Preserve raw GRD and logs. Write final GeoTIFFs separately.
- Do not redistribute ANUSPLIN executables unless their licence explicitly permits it.

Read `references/workflow.md` for design assumptions and `references/parameters.md` when changing templates or sampling defaults.

