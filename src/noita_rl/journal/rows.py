import csv
from pathlib import Path


def read_rows(path: Path) -> list[dict[str, str]]:
    text = Path(path).read_text(encoding="utf-8", errors="replace").replace("\x00", "")
    rows = list(csv.DictReader(text.splitlines()))
    good = []
    for row in rows:
        try:
            int(row.get("step") or "")
        except ValueError:
            continue
        if None not in row and row.get("is_success") in ("True", "False"):
            good.append(row)
    return good


def by_difficulty(rows: list[dict], width: float = 0.1) -> dict[float, tuple[int, int]]:
    bins: dict[float, list[int]] = {}
    for row in rows:
        if row.get("difficulty") in (None, ""):
            continue
        bands = round(1 / width)
        start = round(min(int(float(row["difficulty"]) / width + 1e-9), bands - 1) * width, 2)
        tally = bins.setdefault(start, [0, 0])
        tally[0] += row["is_success"] == "True"
        tally[1] += 1
    return {start: (wins, total) for start, (wins, total) in sorted(bins.items())}
