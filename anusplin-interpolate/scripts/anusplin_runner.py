"""Python 3 ANUSPLIN process runner with resumable stages."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class Stage:
    name: str
    executable: str
    config: str
    expected_outputs: tuple[str, ...]


DEFAULT_STAGES = (
    Stage("selnot", "selnot.exe", "1.conf", ("result.not",)),
    Stage("splinb", "splinb.exe", "2.conf", ("result.sur",)),
    Stage("lapgrd", "lapgrd.exe", "3.conf", ("result.grd",)),
)


def _outputs_valid(work_dir: Path, outputs: Iterable[str]) -> bool:
    return all((work_dir / item).is_file() and (work_dir / item).stat().st_size > 0 for item in outputs)


def _log_tail(path: Path, limit: int = 2000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[-limit:]
    except OSError:
        return ""


def run_stage(stage: Stage, work_dir: Path, program_dir: Path, resume: bool = True) -> dict:
    marker = work_dir / f".{stage.name}.done.json"
    if resume and marker.exists() and _outputs_valid(work_dir, stage.expected_outputs):
        return {"stage": stage.name, "status": "skipped", "reason": "valid completion marker"}

    executable = program_dir / stage.executable
    config = work_dir / stage.config
    if not executable.is_file():
        raise FileNotFoundError(f"Missing ANUSPLIN executable: {executable}")
    if not config.is_file():
        raise FileNotFoundError(f"Missing stage configuration: {config}")

    log_path = work_dir / f"{stage.name}.log"
    with config.open("rb") as stdin, log_path.open("wb") as log:
        completed = subprocess.run(
            [str(executable)],
            cwd=work_dir,
            stdin=stdin,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=False,
        )
    result = {"stage": stage.name, "status": "completed", "returncode": completed.returncode}
    if completed.returncode != 0:
        raise RuntimeError(f"{stage.name} failed with exit code {completed.returncode}; see {log_path}\n{_log_tail(log_path)}")
    if not _outputs_valid(work_dir, stage.expected_outputs):
        raise RuntimeError(f"{stage.name} did not create valid outputs; see {log_path}\n{_log_tail(log_path)}")
    marker.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def run_job(work_dir: Path, program_dir: Path, resume: bool = True) -> list[dict]:
    work_dir = work_dir.resolve()
    program_dir = program_dir.resolve()
    return [run_stage(stage, work_dir, program_dir, resume=resume) for stage in DEFAULT_STAGES]

