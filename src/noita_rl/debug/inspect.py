from collections import Counter
from typing import TYPE_CHECKING

from noita_rl.journal.rows import by_difficulty, read_rows

if TYPE_CHECKING:
    from pathlib import Path


def inspect_run(run_dir: "Path", last: int = 200) -> int:
    path = run_dir / "episodes.csv"
    if not path.is_file():
        print(f"No episodes.csv in {run_dir}")
        return 1
    rows = read_rows(path)[-last:]
    print(f"{run_dir.name}: last {len(rows)} episodes")
    success = sum(r["is_success"] == "True" for r in rows)
    print(f"  success rate: {success / len(rows):.1%}" if rows else "  success rate: -")
    print(f"  end reasons: {dict(Counter(r['reason'] for r in rows))}")
    diffs = [float(r["difficulty"]) for r in rows if r.get("difficulty") not in (None, "")]
    if diffs:
        wins = [
            float(r["difficulty"])
            for r in rows
            if r["is_success"] == "True" and r.get("difficulty")
        ]
        print(f"  highest difficulty completed (window): {max(wins) if wins else 0:.2f}")
    damages = [float(r["damage_taken"]) for r in rows if r.get("damage_taken") not in (None, "")]
    if damages:
        print(f"  mean damage taken: {sum(damages) / len(damages):.2f}")
    bins = by_difficulty(rows)
    if bins:
        print("  success by difficulty:")
        for start, (wins, total) in bins.items():
            print(f"    {start:.1f}-{start + 0.1:.1f}: {wins / total:.0%} ({total} eps)")
    return 0
