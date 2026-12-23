"""Benchmark score vs training steps for one or more runs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from noita_rl.video import OUTPUT_ROOT


def curve(run: Path) -> dict[int, float]:
    points = {}
    for path in run.glob("benchmarks/curve-step_*.json"):
        result = json.loads(path.read_text(encoding="utf-8"))
        score = result.get("policies", {}).get("sampled", {}).get("score")
        if score is not None:
            points[int(path.stem.split("_")[-1])] = score
    return dict(sorted(points.items()))


def run_paths(runs: list[Path], *, plot: bool = True) -> int:
    curves = {path.name: curve(path) for path in runs}
    steps = sorted({s for c in curves.values() for s in c})
    print(f"{'run':<24}" + "".join(f"{s // 1000:>6}k" for s in steps))
    for name, points in curves.items():
        print(f"{name:<24}" + "".join(f"{points[s]:>7.0%}" if s in points else f"{'':>7}" for s in steps))
    if plot and steps:
        try:
            import matplotlib.pyplot as plt

            fig, ax = plt.subplots(figsize=(8, 4))
            for name, points in curves.items():
                xs, ys = zip(*sorted(points.items()))
                ax.plot(xs, ys, marker="o", label=name)
            ax.set_xlabel("training step")
            ax.set_ylabel("benchmark score (sampled)")
            ax.set_ylim(0, 1)
            ax.legend(fontsize=8)
            ax.grid(True, alpha=0.3)
            out = OUTPUT_ROOT / "debug"
            out.mkdir(parents=True, exist_ok=True)
            path = out / "benchmark_curve.png"
            fig.savefig(path, dpi=120, bbox_inches="tight")
            plt.close(fig)
            print(f"Wrote {path}")
        except ImportError:
            print("Install matplotlib for a plot: uv sync --extra tracking", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print("Usage: noita-rl debug curve runs/<run> ...")
        return 1
    return run_paths([Path(a) for a in args])