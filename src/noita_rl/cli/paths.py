from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

OUTPUT_DIR = Path("output")
RUNS_DIR = OUTPUT_DIR / "runs"
JOBS_DIR = OUTPUT_DIR / "jobs"
CATALOG_DIR = OUTPUT_DIR / "catalog"
DIST_DIR = OUTPUT_DIR / "dist"


class RunKind(StrEnum):
    TRAIN = "train"
    PLAY = "play"
    DUMP_OBS = "dump-obs"
    DUMP_ALL = "dump-all"
    VERIFY = "verify"
    EVALUATE = "evaluate"
    RECORD = "record"
    REPLAY = "replay"
    MAP = "map"


def under_output(path: Path | str) -> Path:
    p = Path(path)
    if p.is_absolute() or p.parts[:1] == (OUTPUT_DIR.name,):
        return p
    return OUTPUT_DIR / p


def new_run(kind: RunKind, *labels: str) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    parts = [stamp, kind.value, *[part for part in labels if part]]
    return RUNS_DIR / "-".join(parts)
