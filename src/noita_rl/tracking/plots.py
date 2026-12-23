"""Matplotlib figures for MLflow artifacts."""

from __future__ import annotations

import io
from pathlib import Path

from noita_rl.compare import by_difficulty


def _rows(episodes_csv: Path) -> list[dict]:
    from noita_rl.training.logger import read_rows

    return read_rows(episodes_csv) if episodes_csv.is_file() else []


def success_vs_steps(episodes_csv: Path, window: int = 100):
    import matplotlib.pyplot as plt

    rows = _rows(episodes_csv)
    if not rows:
        return None
    steps, rates = [], []
    for i in range(window, len(rows) + 1, max(1, window // 2)):
        chunk = rows[i - window:i]
        steps.append(int(chunk[-1]["step"]))
        rates.append(sum(r["is_success"] == "True" for r in chunk) / len(chunk))
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(steps, rates)
    ax.set_xlabel("training step")
    ax.set_ylabel(f"success rate (last {window})")
    ax.set_ylim(0, 1)
    ax.grid(True, alpha=0.3)
    return _fig_bytes(fig)


def difficulty_bars(episodes_csv: Path, last: int = 500):
    import matplotlib.pyplot as plt

    rows = _rows(episodes_csv)[-last:]
    bins = by_difficulty(rows)
    if not bins:
        return None
    labels = [f"{k:.1f}" for k in bins]
    values = [wins / total for wins, total in bins.values()]
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(labels, values)
    ax.set_xlabel("difficulty bin")
    ax.set_ylabel("success rate")
    ax.set_ylim(0, 1)
    return _fig_bytes(fig)


def benchmark_curve(run_dir: Path):
    import json

    import matplotlib.pyplot as plt

    points = {}
    for path in sorted(run_dir.glob("benchmarks/curve-step_*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            score = data.get("policies", {}).get("sampled", {}).get("score")
            if score is not None:
                points[int(path.stem.split("_")[-1])] = float(score)
        except (OSError, ValueError):
            continue
    if not points:
        return None
    xs, ys = zip(*sorted(points.items()))
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(xs, ys, marker="o")
    ax.set_xlabel("training step")
    ax.set_ylabel("benchmark score (sampled)")
    ax.set_ylim(0, 1)
    ax.grid(True, alpha=0.3)
    return _fig_bytes(fig)


def _fig_bytes(fig) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=120, bbox_inches="tight")
    import matplotlib.pyplot as plt

    plt.close(fig)
    return buf.getvalue()