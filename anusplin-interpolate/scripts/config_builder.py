"""Build configurations compatible with the supplied China ANUSPLIN templates."""

from __future__ import annotations

import math
from pathlib import Path


def fortran_record_format(projected: bool) -> tuple[str, str]:
    if projected:
        return "(a9,2f16.3,2f12.3)", "{id:9d}{x:16.3f}{y:16.3f}{z:12.3f}{value:12.3f}\n"
    return "(a9,2f12.6,2f12.3)", "{id:9d}{x:12.6f}{y:12.6f}{z:12.3f}{value:12.3f}\n"


def grid_shape(bounds: tuple[float, float, float, float], resolution: float) -> tuple[int, int]:
    xmin, ymin, xmax, ymax = bounds
    if resolution <= 0 or xmax <= xmin or ymax <= ymin:
        raise ValueError("Invalid bounds or resolution")
    return math.ceil((xmax - xmin) / resolution), math.ceil((ymax - ymin) / resolution)


def write_dat(path: Path, records, projected: bool) -> int:
    _, pattern = fortran_record_format(projected)
    count = 0
    with path.open("w", encoding="ascii", newline="\n") as handle:
        for count, record in enumerate(records, start=1):
            x, y, elevation, value = record
            handle.write(pattern.format(id=count, x=x, y=y, z=elevation, value=value))
    return count


def build_configs(
    work_dir: Path,
    dat_path: Path,
    dem_path: Path,
    bounds: tuple[float, float, float, float],
    elevation_range: tuple[float, float],
    resolution: float,
    record_count: int,
    knot_count: int,
    projected: bool,
    surface_units_code: int = 0,
) -> None:
    """Generate the three configs from the known working template family.

    Projected-coordinate configs are generated for inspection but must be verified on a
    small representative run because the supplied project only demonstrates degree grids.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    fmt, _ = fortran_record_format(projected)
    xmin, ymin, xmax, ymax = bounds
    zmin, zmax = elevation_range
    grid_shape(bounds, resolution)
    prefix = (work_dir / "result").as_posix()
    dat = dat_path.resolve().as_posix()
    dem = dem_path.resolve().as_posix()
    if not 0 <= surface_units_code <= 8:
        raise ValueError("surface_units_code must be between 0 and 8")
    if not 1 <= knot_count <= record_count:
        raise ValueError(f"knot_count must be between 1 and {record_count}")

    conf1 = f"""2
1
0
0
{xmin} {xmax} 0 5
{ymin} {ymax} 0 5
{zmin} {zmax} 1 1
1
0
1
0
{dat}
{record_count}
9
{fmt}
{prefix}.not
{prefix}.rej
{knot_count}
"""
    conf2 = f"""{prefix}
{surface_units_code}
2
1
0
0
{xmin} {xmax} 0 5
{ymin} {ymax} 0 5
{zmin} {zmax} 1 1
1
0
3
1
0
1
1
{dat}
{record_count}
9
{fmt}
{prefix}.not
{knot_count}




{prefix}.sur



"""
    conf3 = f"""{prefix}.sur
1
1

1
1
{xmin} {xmax} {resolution}
2
{ymin} {ymax} {resolution}
0
2
{dem}
2
-9999.0
{prefix}.grd
(1200f10.2)
"""
    (work_dir / "1.conf").write_text(conf1, encoding="ascii", newline="\n")
    (work_dir / "2.conf").write_text(conf2, encoding="ascii", newline="\n")
    (work_dir / "3.conf").write_text(conf3, encoding="ascii", newline="\n")

