"""`noita-rl compare`: side-by-side summary of training runs (from their episodes.csv).

    uv run noita-rl compare runs/*ppo* runs/*reinforce*
    uv run noita-rl compare runs/baseline/*      # with curricula and benchmark scores

'rooms' is what a run trained on: its course, or a curriculum (fixed 0.5, or 0.5+-0.5 for a
range). 'bench' is the latest `noita-rl benchmark` score in the run's benchmarks/ folder:
sampled / greedy actions, on rooms no run trains on.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from noita_rl.training.logger import read_rows


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("runs", type=Path, nargs="+", help="Run directories")
    parser.add_argument("--last", type=int, default=100, help="Window for the 'recent' columns (default: 100)")
    parser.add_argument("--by-difficulty", action="store_true",
                        help="Also: success rate by difficulty over each curriculum run's last --last episodes")
    parser.set_defaults(func=run)


def summarize(run: Path, last: int) -> dict:
    config = {}
    if (run / "config.json").is_file():
        config = json.loads((run / "config.json").read_text(encoding="utf-8"))
    rows = read_rows(run / "episodes.csv") if (run / "episodes.csv").is_file() else []
    recent = rows[-last:]

    def rate(items):
        return sum(r["is_success"] == "True" for r in items) / len(items) if items else 0.0

    def mean_return(items):
        return sum(float(r["return"]) for r in items) / len(items) if items else 0.0

    curriculum = config.get("curriculum") or {}
    if curriculum:
        spread = curriculum.get("spread", 0)
        rooms = f"{curriculum.get('rule', 'fixed')} {curriculum.get('difficulty', 0):g}" + (f"+-{spread:g}" if spread else "")
    else:
        rooms = str(config.get("env_params", {}).get("course", "course"))
    return {
        "run": run.name, "rooms": rooms, "bench": benchmark_scores(run), "agent": config.get("agent", "?"), "env": config.get("env", "?"),
        "steps": int(rows[-1]["step"]) if rows else 0, "episodes": len(rows),
        "success": rate(rows), "recent_success": rate(recent), "recent_return": mean_return(recent),
        "best_room": max((int(r["room"]) for r in rows if r["is_success"] == "True" and r["room"]), default=0),
    }


def benchmark_scores(run: Path) -> str:
    """'sampled / greedy' from the newest benchmark result with both, else '-'."""
    for path in sorted((run / "benchmarks").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            policies = json.loads(path.read_text(encoding="utf-8")).get("policies", {})
        except (OSError, ValueError):
            continue
        scores = [policies.get(mode, {}).get("score") for mode in ("sampled", "greedy")]
        if any(score is not None for score in scores):
            return " / ".join("-" if score is None else f"{score:.0%}" for score in scores)
    return "-"


def run(args: argparse.Namespace) -> int:
    summaries = [summarize(path, args.last) for path in args.runs if path.is_dir()]
    if not summaries:
        print("No run directories given.")
        return 1
    header = (f"{'run':<24} {'agent':<6} {'rooms':<14} {'steps':>8} {'episodes':>8} "
              f"{'success':>8} {f'last {args.last}':>8} {'return':>7} {'bench S / G':>12}")
    print(header)
    print("-" * len(header))
    for s in sorted(summaries, key=lambda s: s["recent_success"], reverse=True):
        print(f"{s['run'][:24]:<24} {s['agent'][:6]:<6} {s['rooms'][:14]:<14} {s['steps']:>8} {s['episodes']:>8} "
              f"{s['success']:>8.1%} {s['recent_success']:>8.1%} {s['recent_return']:>7.2f} {s['bench']:>12}")
    print(f"\n'last {args.last}': success rate over each run's last {args.last} episodes (on its own rooms); "
          "'return': their mean return; 'bench': held-out benchmark score, sampled / greedy actions.")
    if args.by_difficulty:
        print_by_difficulty([path for path in args.runs if path.is_dir()], args.last)
    return 0


def by_difficulty(rows: list[dict], width: float = 0.1) -> dict[float, tuple[int, int]]:
    """{bin start: (successes, episodes)} over rows that carry a difficulty."""
    bins: dict[float, list[int]] = {}
    for row in rows:
        if row.get("difficulty") in (None, ""):
            continue
        bands = round(1 / width)  # int() with a nudge: 0.5 // 0.1 is 4.0 in floating point
        start = round(min(int(float(row["difficulty"]) / width + 1e-9), bands - 1) * width, 2)
        tally = bins.setdefault(start, [0, 0])
        tally[0] += row["is_success"] == "True"
        tally[1] += 1
    return {start: (wins, total) for start, (wins, total) in sorted(bins.items())}


def print_by_difficulty(runs: list[Path], last: int) -> None:
    starts = [round(i / 10, 1) for i in range(10)]
    print(f"\nSuccess by difficulty, last {last} episodes (episodes in brackets):")
    print(f"{'run':<24} " + " ".join(f"{f'{s:.1f}-{s + 0.1:.1f}':>11}" for s in starts))
    for run in runs:
        rows = read_rows(run / "episodes.csv")[-last:] if (run / "episodes.csv").is_file() else []
        bins = by_difficulty(rows)
        if not bins:
            continue
        cells = [f"{bins[s][0] / bins[s][1]:>5.0%} ({bins[s][1]:>3})" if s in bins else f"{'':>11}" for s in starts]
        print(f"{run.name[:24]:<24} " + " ".join(cells))
