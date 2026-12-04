"""Dependency-free deterministic spatial sampling helpers."""

from __future__ import annotations

import math


def balanced_indices(rows: int, cols: int, max_points: int) -> list[tuple[int, int]]:
    """Return deterministic, approximately square, cell-centre indices."""
    if min(rows, cols, max_points) <= 0:
        raise ValueError("rows, cols, and max_points must be positive")
    total = rows * cols
    if total <= max_points:
        return [(r, c) for r in range(rows) for c in range(cols)]
    aspect = cols / rows
    sample_rows = max(1, round(math.sqrt(max_points / aspect)))
    sample_cols = max(1, max_points // sample_rows)
    while sample_rows * sample_cols > max_points:
        sample_cols -= 1

    def centres(length: int, count: int) -> list[int]:
        return [min(length - 1, int((i + 0.5) * length / count)) for i in range(count)]

    return [(r, c) for r in centres(rows, sample_rows) for c in centres(cols, sample_cols)]


