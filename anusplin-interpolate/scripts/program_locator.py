"""Locate, validate, and remember a licensed local ANUSPLIN 4.36 installation."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path


REQUIRED_EXECUTABLES = ("selnot.exe", "splinb.exe", "lapgrd.exe")
OPTIONAL_EXECUTABLES = ("splina.exe", "lappnt.exe", "addnot.exe", "delnot.exe", "gcvgml.exe", "avgcvb.exe")


def default_config_path() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "anusplin-interpolate" / "config.json"
    return Path.home() / ".anusplin-interpolate" / "config.json"


def validate_program_dir(path: str | Path, probe_version: bool = False) -> dict:
    directory = Path(path).expanduser().resolve()
    if not directory.is_dir():
        raise FileNotFoundError(f"ANUSPLIN program directory does not exist: {directory}")
    missing = [name for name in REQUIRED_EXECUTABLES if not (directory / name).is_file()]
    if missing:
        raise FileNotFoundError(f"Not a compatible ANUSPLIN 4.36 directory; missing: {', '.join(missing)}")
    optional = [name for name in OPTIONAL_EXECUTABLES if (directory / name).is_file()]
    version = None
    if probe_version:
        try:
            completed = subprocess.run([str(directory / "splinb.exe")], input=b"", stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, timeout=5, check=False)
            lines = completed.stdout.decode("utf-8", errors="replace").splitlines()
            version = next((line.strip() for line in lines if "SPLINB" in line.upper() and "VERSION" in line.upper()), None)
        except (OSError, subprocess.SubprocessError, IndexError):
            version = None
    return {"program_dir": str(directory), "required": list(REQUIRED_EXECUTABLES),
            "optional_found": optional, "version": version}


def save_program_dir(path: str | Path, config_path: str | Path | None = None) -> dict:
    result = validate_program_dir(path, probe_version=True)
    destination = Path(config_path) if config_path else default_config_path()
    destination = destination.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = {"program_dir": result["program_dir"], "detected_version": result["version"]}
    destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {**result, "config_path": str(destination)}


def _configured_candidate(config_path: str | Path | None) -> Path | None:
    source = Path(config_path) if config_path else default_config_path()
    try:
        payload = json.loads(source.expanduser().read_text(encoding="utf-8"))
        return Path(payload["program_dir"])
    except (OSError, KeyError, TypeError, json.JSONDecodeError):
        return None


def _nearby_candidates(search_root: str | Path | None = None):
    skill_root = Path(__file__).resolve().parent.parent
    roots = [Path(search_root).resolve() if search_root else Path.cwd().resolve(), skill_root, skill_root.parent]
    seen: set[Path] = set()
    for root in roots:
        for candidate in (root / "anusplin_program", root / "runtime" / "anusplin_program",
                          root / "inter_ssp2_001-120" / "anusplin_program"):
            if candidate not in seen:
                seen.add(candidate)
                yield candidate
    root = roots[0]
    visited = 0
    for current, directories, _files in os.walk(root):
        visited += 1
        current_path = Path(current)
        depth = len(current_path.relative_to(root).parts)
        if depth >= 3 or visited >= 500:
            directories[:] = []
        for name in list(directories):
            if name.lower() == "anusplin_program":
                candidate = current_path / name
                if candidate not in seen:
                    seen.add(candidate)
                    yield candidate


def locate_program_dir(explicit: str | Path | None = None, config_path: str | Path | None = None,
                       search_root: str | Path | None = None) -> dict:
    candidates: list[tuple[str, Path | None]] = [
        ("explicit", Path(explicit) if explicit else None),
        ("environment", Path(os.environ["ANUSPLIN_PROGRAM_DIR"]) if os.environ.get("ANUSPLIN_PROGRAM_DIR") else None),
        ("saved_config", _configured_candidate(config_path)),
    ]
    candidates.extend(("automatic_search", item) for item in _nearby_candidates(search_root))
    checked = []
    for source, candidate in candidates:
        if candidate is None:
            continue
        checked.append(str(candidate))
        try:
            return {**validate_program_dir(candidate, probe_version=True), "source": source}
        except (OSError, FileNotFoundError):
            continue
    raise FileNotFoundError(
        "Cannot find a compatible ANUSPLIN 4.36 program directory. "
        "Select the folder containing selnot.exe, splinb.exe, and lapgrd.exe once with "
        "'configure-program --program-dir <folder>'. Checked: " + (", ".join(checked) or "no candidates")
    )

