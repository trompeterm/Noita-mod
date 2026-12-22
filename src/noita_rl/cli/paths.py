from pathlib import Path

OUTPUT_DIR = Path("output")
RUNS_DIR = OUTPUT_DIR / "runs"
DIST_DIR = OUTPUT_DIR / "dist"


def under_output(path: Path | str) -> Path:
    p = Path(path)
    if p.is_absolute() or p.parts[:1] == (OUTPUT_DIR.name,):
        return p
    return OUTPUT_DIR / p
