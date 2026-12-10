"""Immutable, versioned storage for legacy diagnostic runs.

Each run is written once to ``legacy_runs/<utc>_<sha256>.json`` with
provenance metadata, and ``legacy_latest.json`` is updated atomically as a
pointer copy for demo/fresh-clone display. Loading picks the newest valid,
non-simulated run; malformed or simulated files are ignored.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

BENCHMARKS_DIR = Path(__file__).resolve().parents[1] / "data" / "benchmarks"
RUNS_DIRNAME = "legacy_runs"
LATEST_FILENAME = "legacy_latest.json"


def _is_simulated(payload: dict) -> bool:
    return any(
        "simulated" in str(c.get("metric_provenance", "")).lower()
        for c in payload.get("configs", [])
        if isinstance(c, dict)
    )


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def save_legacy_run(payload: dict, base_dir: Path | None = None) -> Path:
    """Save one immutable run file and refresh the latest pointer copy."""
    if _is_simulated(payload):
        raise ValueError("simulated legacy results are not saved")
    base = base_dir or BENCHMARKS_DIR
    created = datetime.now(timezone.utc)
    record = dict(payload)
    record["run_metadata"] = {
        "created_at": created.isoformat(),
        "source": "legacy_diagnostic",
    }
    text = json.dumps(record, indent=2, sort_keys=True)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    stamp = created.strftime("%Y%m%dT%H%M%S%fZ")
    run_path = base / RUNS_DIRNAME / f"legacy_{stamp}_{digest}.json"
    if not run_path.exists():
        _atomic_write(run_path, text)
    _atomic_write(base / LATEST_FILENAME, text)
    return run_path


def _valid_payload(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("configs") or _is_simulated(data):
        return None
    return data


def load_latest_legacy_run(base_dir: Path | None = None) -> dict | None:
    """Return newest valid run payload, or None if none exists."""
    base = base_dir or BENCHMARKS_DIR
    candidates: list[tuple[str, dict]] = []
    runs_dir = base / RUNS_DIRNAME
    paths = list(runs_dir.glob("legacy_*.json")) if runs_dir.is_dir() else []
    latest = base / LATEST_FILENAME
    if latest.exists():
        paths.append(latest)
    for path in paths:
        data = _valid_payload(path)
        if data is None:
            continue
        created = str(data.get("run_metadata", {}).get("created_at", ""))
        candidates.append((created or path.name, data))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[-1][1]
