"""`noita-rl compare`: side-by-side summary of training runs (from their episodes.csv).

    uv run noita-rl compare runs/*ppo* runs/*reinforce*
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("runs", type=Path, nargs="+", help="Run directories")
    parser.add_argument("--last", type=int, default=100, help="Window for the 'recent' columns (default: 100)")
    parser.set_defaults(func=run)


def summarize(run: Path, last: int) -> dict:
    config = {}
    if (run / "config.json").is_file():
        config = json.loads((run / "config.json").read_text(encoding="utf-8"))
    rows = []
    if (run / "episodes.csv").is_file():
        with (run / "episodes.csv").open(newline="", encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
    recent = rows[-last:]

    def rate(items):
        return sum(r["is_success"] == "True" for r in items) / len(items) if items else 0.0

    def mean_return(items):
        return sum(float(r["return"]) for r in items) / len(items) if items else 0.0

    return {
        "run": run.name, "agent": config.get("agent", "?"), "env": config.get("env", "?"),
        "steps": int(rows[-1]["step"]) if rows else 0, "episodes": len(rows),
        "success": rate(rows), "recent_success": rate(recent), "recent_return": mean_return(recent),
        "best_room": max((int(r["room"]) for r in rows if r["is_success"] == "True" and r["room"]), default=0),
    }


def run(args: argparse.Namespace) -> int:
    summaries = [summarize(path, args.last) for path in args.runs if path.is_dir()]
    if not summaries:
        print("No run directories given.")
        return 1
    header = (f"{'run':<36} {'agent':<10} {'env':<6} {'steps':>8} {'episodes':>8} "
              f"{'success':>8} {f'last {args.last}':>8} {'return':>8} {'room':>5}")
    print(header)
    print("-" * len(header))
    for s in sorted(summaries, key=lambda s: s["recent_success"], reverse=True):
        print(f"{s['run'][:36]:<36} {s['agent']:<10} {s['env']:<6} {s['steps']:>8} {s['episodes']:>8} "
              f"{s['success']:>8.1%} {s['recent_success']:>8.1%} {s['recent_return']:>8.2f} {s['best_room']:>5}")
    print(f"\n'last {args.last}': success rate over each run's last {args.last} episodes; "
          "'return': their mean return; 'room': highest room ever cleared.")
    return 0
