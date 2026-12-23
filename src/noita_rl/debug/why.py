"""Break down episode success by curriculum fields and legacy room features."""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path

from noita_rl.generator import LAVA, ROCK, make_room, parse_room_name
from noita_rl.provision import STEEL, WIDTH
from noita_rl.training.logger import read_rows


def movement_features(room) -> dict[str, str]:
    cells = {(x, y): room.tiles[y * WIDTH + x] for y in range(1, 18) for x in range(1, WIDTH - 1)}
    walls = [x for (x, y), m in cells.items() if m == STEEL]
    wall_height = max((sum(1 for y in range(1, 18) if cells[(x, y)] == STEEL) for x in set(walls)), default=0)
    raised = room.spawn[1] < 16
    tunnel = any(cells[(x, 1)] == ROCK for x in range(1, WIDTH - 1))
    goal_floor = room.goal[3]
    return {
        "side": "left" if room.goal[0] < room.spawn[0] else "right",
        "lava": str(any(m == LAVA for m in cells.values())),
        "ledge": str(goal_floor < (14 if raised else 17)),
        "tunnel": str(tunnel),
        "wall": "none" if not wall_height else "1-3" if wall_height <= 3 else "4+",
    }


def skill_bins(rows: list[dict]) -> None:
    groups: dict[tuple[str, str], list[bool]] = defaultdict(list)
    for row in rows:
        skill = row.get("skill") or "(none)"
        diff = row.get("difficulty") or "?"
        band = f"{float(diff):.1f}" if diff not in ("", "?") else "?"
        groups[("skill", skill)].append(row["is_success"] == "True")
        groups[("difficulty", band)].append(row["is_success"] == "True")
        if row.get("replay") in ("True", "False"):
            groups[("replay", row["replay"])].append(row["is_success"] == "True")
        if row.get("damage_taken") not in (None, ""):
            dmg = float(row["damage_taken"])
            bucket = "0" if dmg <= 0 else "0-1" if dmg <= 1 else "1-2" if dmg <= 2 else "2+"
            groups[("damage", bucket)].append(row["is_success"] == "True")
    for (key, value), wins in sorted(groups.items()):
        print(f"  {key:<11}{value:<12} {sum(wins) / len(wins):>5.0%} of {len(wins)}")


def run(run_dir: Path, last: int = 500) -> int:
    path = run_dir / "episodes.csv"
    if not path.is_file():
        print(f"No episodes.csv in {run_dir}")
        return 1
    rows = read_rows(path)[-last:]
    print(f"{run_dir.name}: {len(rows)} episodes; reasons {dict(Counter(r['reason'] for r in rows))}")
    skill_bins(rows)
    legacy_rows = [r for r in rows if (r.get("room_name") or "").startswith("g")]
    if legacy_rows:
        print("\nGenerated movement rooms (feature breakdown):")
        groups: dict[tuple[str, str], list[bool]] = defaultdict(list)
        for row in legacy_rows:
            for key, value in movement_features(make_room(*parse_room_name(row["room_name"]))).items():
                groups[(key, value)].append(row["is_success"] == "True")
        for (key, value), wins in sorted(groups.items()):
            print(f"  {key:<7}{value:<6} {sum(wins) / len(wins):>5.0%} of {len(wins)}")
    return 0