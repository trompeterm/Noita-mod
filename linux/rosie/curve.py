"""Benchmark score against training steps, from curve.sbatch's results.

    python linux/rosie/curve.py runs/baseline/uniform-s0 runs/baseline/course-s0 ...
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def curve(run: Path) -> dict[int, float]:
    points = {}
    for path in run.glob("benchmarks/curve-step_*.json"):
        result = json.loads(path.read_text(encoding="utf-8"))
        score = result.get("policies", {}).get("sampled", {}).get("score")
        if score is not None:
            points[int(path.stem.split("_")[-1])] = score
    return dict(sorted(points.items()))


def main(runs: list[str]) -> None:
    curves = {Path(r).name: curve(Path(r)) for r in runs}
    steps = sorted({s for c in curves.values() for s in c})
    print(f"{'run':<16}" + "".join(f"{s // 1000:>6}k" for s in steps))
    for name, points in curves.items():
        print(f"{name:<16}" + "".join(f"{points[s]:>7.0%}" if s in points else f"{'':>7}" for s in steps))


if __name__ == "__main__":
    main(sys.argv[1:])
