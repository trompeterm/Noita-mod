from __future__ import annotations

from pathlib import Path

OUTPUT_DIR = Path("output")
RUNS_DIR = OUTPUT_DIR / "runs"
DIST_DIR = OUTPUT_DIR / "dist"


def under_output(path: Path | str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else OUTPUT_DIR / p
