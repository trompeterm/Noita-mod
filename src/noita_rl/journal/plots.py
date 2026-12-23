import io
import json
from typing import TYPE_CHECKING

from noita_rl.journal.rows import by_difficulty, read_rows

if TYPE_CHECKING:
    from pathlib import Path

    from matplotlib.figure import Figure

try:
    import matplotlib.pyplot as plt
except ImportError:
    plt = None


def success_vs_steps(episodes_csv: "Path", window: int = 100) -> bytes | None:
    if plt is None:
        return None
    rows = read_rows(episodes_csv) if episodes_csv.is_file() else []
    if not rows:
        return None
    steps, rates = [], []
    for i in range(window, len(rows) + 1, max(1, window // 2)):
        chunk = rows[i - window : i]
        steps.append(int(chunk[-1]["step"]))
        rates.append(sum(r["is_success"] == "True" for r in chunk) / len(chunk))
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(steps, rates)
    ax.set_xlabel("training step")
    ax.set_ylabel(f"success rate (last {window})")
    ax.set_ylim(0, 1)
    ax.grid(visible=True, alpha=0.3)
    return _fig_bytes(fig)


def difficulty_bars(episodes_csv: "Path", last: int = 500) -> bytes | None:
    if plt is None:
        return None
    rows = read_rows(episodes_csv)[-last:] if episodes_csv.is_file() else []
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


def benchmark_curve(run_dir: "Path") -> bytes | None:
    if plt is None:
        return None
    points = {}
    for path in sorted(run_dir.glob("benchmarks/curve-step_*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        score = data.get("policies", {}).get("sampled", {}).get("score")
        if score is not None:
            points[int(path.stem.split("_")[-1])] = float(score)
    if not points:
        return None
    xs, ys = zip(*sorted(points.items()), strict=True)
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(xs, ys, marker="o")
    ax.set_xlabel("training step")
    ax.set_ylabel("benchmark score (sampled)")
    ax.set_ylim(0, 1)
    ax.grid(visible=True, alpha=0.3)
    return _fig_bytes(fig)


def _fig_bytes(fig: "Figure") -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=120, bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()
