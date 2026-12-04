"""Command-line entry point for raster-to-ANUSPLIN processing."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from anusplin_runner import run_job
from config_builder import build_configs
from program_locator import locate_program_dir, save_program_dir
from sampling import balanced_indices


def parse_resolution(text: str) -> tuple[float, str]:
    value = text.strip().lower()
    for suffix in ("deg", "m"):
        if value.endswith(suffix):
            number = float(value[: -len(suffix)])
            if number <= 0:
                raise ValueError("Resolution must be positive")
            return number, suffix
    raise ValueError("Resolution must end with 'deg' or 'm', for example 0.01deg or 1000m")


def _spatial():
    try:
        import spatial_ops
        return spatial_ops
    except ImportError as exc:
        raise RuntimeError(f"Install scripts/requirements.txt before spatial processing: {exc}") from exc


def command_doctor(args) -> int:
    try:
        spatial = _spatial()
        detail = f"available ({spatial.rasterio.__version__})"
        ready = True
    except RuntimeError as exc:
        detail, ready = str(exc), False
    try:
        program = locate_program_dir(args.program_dir, args.program_config, args.search_root)
        program_ready = True
    except FileNotFoundError as exc:
        program, program_ready = {"error": str(exc)}, False
    print(json.dumps({"python": sys.version, "spatial_dependencies": ready, "detail": detail,
                      "anusplin_ready": program_ready, "anusplin": program}, ensure_ascii=False, indent=2))
    return 0 if ready and program_ready else 2


def command_configure_program(args) -> int:
    print(json.dumps(save_program_dir(args.program_dir, args.program_config), ensure_ascii=False, indent=2))
    return 0


def command_find_program(args) -> int:
    print(json.dumps(locate_program_dir(args.program_dir, args.program_config, args.search_root),
                     ensure_ascii=False, indent=2))
    return 0


def command_sample(args) -> int:
    points = balanced_indices(args.rows, args.cols, args.max_points)
    print(json.dumps({"count": len(points), "first": points[:5], "last": points[-5:]}, indent=2))
    return 0


def _inspect_from_args(args):
    resolution, unit = parse_resolution(args.resolution)
    if args.points:
        return _spatial().inspect_point_inputs(
            args.points, args.dem, args.boundary, resolution, unit, args.points_crs, args.target_crs,
            args.x_column, args.y_column, args.elevation_column, args.value_column,
        )
    return _spatial().inspect_inputs(args.input, args.dem, args.boundary, resolution, unit, args.target_crs)


def command_inspect(args) -> int:
    report = _inspect_from_args(args)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def command_prepare(args) -> int:
    profile_caps = {"fast": 2000, "balanced": 4500, "quality": None}
    manifest = _inspect_from_args(args)
    if manifest["source_type"] == "points":
        report = _spatial().prepare_point_workspace(manifest, Path(args.workspace), args.profile,
                                                    args.min_points, args.max_knots, args.variable_type)
    else:
        max_points = args.max_points if args.max_points is not None else profile_caps[args.profile]
        report = _spatial().prepare_workspace(manifest, Path(args.workspace), max_points,
                                              args.min_points, args.profile, args.max_knots, args.variable_type)
    print(json.dumps({"workspace": str(Path(args.workspace).resolve()), "jobs": report["jobs"]}, ensure_ascii=False, indent=2))
    return 0


def command_build_config(args) -> int:
    resolution, unit = parse_resolution(args.resolution)
    build_configs(Path(args.workspace), Path(args.dat), Path(args.dem), tuple(args.bounds),
                  tuple(args.elevation_range), resolution, args.record_count, args.knot_count, unit == "m")
    return 0


def command_run(args) -> int:
    workspace = Path(args.workspace)
    job_dirs = sorted(path.parent for path in workspace.glob("jobs/*/1.conf"))
    if not job_dirs and (workspace / "1.conf").is_file():
        job_dirs = [workspace]
    if not job_dirs:
        raise FileNotFoundError(f"No prepared jobs found under {workspace}")
    program = locate_program_dir(args.program_dir, args.program_config, args.search_root)
    program_dir = Path(program["program_dir"])
    report = [{"job": path.name, "stages": run_job(path, program_dir, args.resume)} for path in job_dirs]
    report_path = workspace / "run-report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(report_path)
    return 0


def command_export(args) -> int:
    print(json.dumps(_spatial().export_workspace(Path(args.workspace), args.variable_type), ensure_ascii=False, indent=2))
    return 0


def add_spatial_inputs(parser):
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", action="append", help="Raster file or directory; repeat as needed")
    source.add_argument("--points", help="CSV, TSV, XLSX, or XLS point table")
    parser.add_argument("--dem", required=True)
    parser.add_argument("--boundary", required=True)
    parser.add_argument("--resolution", required=True, help="For example 0.01deg or 1000m")
    parser.add_argument("--target-crs")
    parser.add_argument("--points-crs", default="EPSG:4326")
    parser.add_argument("--x-column")
    parser.add_argument("--y-column")
    parser.add_argument("--elevation-column")
    parser.add_argument("--value-column", action="append")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ANUSPLIN point-table and raster interpolation")
    sub = parser.add_subparsers(dest="command", required=True)
    doctor = sub.add_parser("doctor"); doctor.add_argument("--program-dir"); doctor.add_argument("--program-config"); doctor.add_argument("--search-root"); doctor.set_defaults(func=command_doctor)
    configure = sub.add_parser("configure-program"); configure.add_argument("--program-dir", required=True); configure.add_argument("--program-config"); configure.set_defaults(func=command_configure_program)
    find_program = sub.add_parser("find-program"); find_program.add_argument("--program-dir"); find_program.add_argument("--program-config"); find_program.add_argument("--search-root"); find_program.set_defaults(func=command_find_program)
    sample = sub.add_parser("sample"); sample.add_argument("--rows", type=int, required=True); sample.add_argument("--cols", type=int, required=True); sample.add_argument("--max-points", type=int, required=True); sample.set_defaults(func=command_sample)
    inspect = sub.add_parser("inspect"); add_spatial_inputs(inspect); inspect.set_defaults(func=command_inspect)
    prepare = sub.add_parser("prepare"); add_spatial_inputs(prepare); prepare.add_argument("--workspace", required=True); prepare.add_argument("--profile", choices=("fast", "balanced", "quality"), default="balanced"); prepare.add_argument("--variable-type", choices=("generic", "precipitation", "temperature"), default="generic"); prepare.add_argument("--max-points", type=int); prepare.add_argument("--max-knots", type=int); prepare.add_argument("--min-points", type=int, default=30); prepare.set_defaults(func=command_prepare)
    config = sub.add_parser("build-config"); config.add_argument("--workspace", required=True); config.add_argument("--dat", required=True); config.add_argument("--dem", required=True); config.add_argument("--resolution", required=True); config.add_argument("--bounds", nargs=4, type=float, required=True); config.add_argument("--elevation-range", nargs=2, type=float, required=True); config.add_argument("--record-count", type=int, required=True); config.add_argument("--knot-count", type=int, required=True); config.set_defaults(func=command_build_config)
    run = sub.add_parser("run"); run.add_argument("--workspace", required=True); run.add_argument("--program-dir"); run.add_argument("--program-config"); run.add_argument("--search-root"); run.add_argument("--resume", action=argparse.BooleanOptionalAction, default=True); run.set_defaults(func=command_run)
    export = sub.add_parser("export"); export.add_argument("--workspace", required=True); export.add_argument("--variable-type", choices=("generic", "precipitation", "temperature")); export.set_defaults(func=command_export)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return args.func(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

