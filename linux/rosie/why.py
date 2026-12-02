"""Break a curriculum run's recent episodes down by what the rooms contained.

    python linux/rosie/why.py runs/baseline/fixed-0.5-s1 [--last 500]

For each episode it regenerates the room from its name (make_room is deterministic) and
groups success by: goal side, lava, ledge, wall height, tunnel. Also counts end reasons.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from noita_rl.generator import LAVA, ROCK, make_room, parse_room_name
from noita_rl.provision import STEEL, WIDTH
from noita_rl.training.logger import read_rows


def features(room) -> dict[str, str]:
    cells = {(x, y): room.tiles[y * WIDTH + x] for y in range(1, 18) for x in range(1, WIDTH - 1)}
    walls = [x for (x, y), m in cells.items() if m == STEEL]
    wall_height = max((sum(1 for y in range(1, 18) if cells[(x, y)] == STEEL) for x in set(walls)), default=0)
    raised = room.spawn[1] < 16  # pits sink into a raised floor, which lifts the spawn
    tunnel = any(cells[(x, 1)] == ROCK for x in range(1, WIDTH - 1))
    goal_floor = room.goal[3]
    return {
        "side": "left" if room.goal[0] < room.spawn[0] else "right",
        "lava": str(any(m == LAVA for m in cells.values())),
        "ledge": str(goal_floor < (14 if raised else 17)),
        "tunnel": str(tunnel),
        "wall": "none" if not wall_height else "1-3" if wall_height <= 3 else "4+",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("--last", type=int, default=500)
    args = parser.parse_args()
    rows = [r for r in read_rows(args.run / "episodes.csv") if r.get("room_name", "").startswith("g")][-args.last:]
    print(f"{args.run.name}: {len(rows)} episodes; reasons {dict(Counter(r['reason'] for r in rows))}")
    groups: dict[tuple[str, str], list[bool]] = defaultdict(list)
    for row in rows:
        for key, value in features(make_room(*parse_room_name(row["room_name"]))).items():
            groups[(key, value)].append(row["is_success"] == "True")
    for (key, value), wins in sorted(groups.items()):
        print(f"  {key:<7}{value:<6} {sum(wins) / len(wins):>5.0%} of {len(wins)}")


if __name__ == "__main__":
    main()
