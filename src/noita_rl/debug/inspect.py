"""Summarize a training run's recent episodes."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from noita_rl.compare import by_difficulty
from noita_rl.training.logger import read_rows


def run(run_dir: Path, last: int = 200) -> int:
    path = run_dir / "episodes.csv"
    if not path.is_file():
        print(f"No episodes.csv in {run_dir}")
        return 1
    rows = read_rows(path)[-last:]
    print(f"{run_dir.name}: last {len(rows)} episodes")
    success = sum(r["is_success"] == "True" for r in rows)
    print(f"  success rate: {success / len(rows):.1%}")
    print(f"  end reasons: {dict(Counter(r['reason'] for r in rows))}")
    diffs = [float(r["difficulty"]) for r in rows if r.get("difficulty") not in (None, "")]
    if diffs:
        wins = [float(r["difficulty"]) for r in rows if r["is_success"] == "True" and r.get("difficulty")]
        print(f"  highest difficulty completed (window): {max(wins) if wins else 0:.2f}")
    finished = [r for r in rows if r.get("room_done") == "True"]
    if finished:
        tries = [int(float(r["room_try"])) for r in finished if r.get("room_try") not in (None, "")]
        if tries:
            print(f"  mean attempts on finished rooms: {sum(tries) / len(tries):.2f}")
    damages = [float(r["damage_taken"]) for r in rows if r.get("damage_taken") not in (None, "")]
    if damages:
        print(f"  mean damage taken: {sum(damages) / len(damages):.2f}")
    bins = by_difficulty(rows)
    if bins:
        print("  success by difficulty:")
        for start, (wins, total) in bins.items():
            print(f"    {start:.1f}-{start + 0.1:.1f}: {wins / total:.0%} ({total} eps)")
    videos = sorted(Path("outputs").rglob("*.mp4"))[:5]
    if videos:
        print("  recent videos (outputs/):")
        for video in videos:
            print(f"    {video}")
    return 0