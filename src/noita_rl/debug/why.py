from collections import Counter, defaultdict
from typing import TYPE_CHECKING

from noita_rl.catalog.nre3 import Material, Room
from noita_rl.generator import LAVA, ROCK, make_room, parse_room_name, spawn_xy
from noita_rl.journal.rows import read_rows

if TYPE_CHECKING:
    from pathlib import Path

STEEL = int(Material.STEEL)
WIDTH = 32
_INNER_TOP = 1
_INNER_BOTTOM = 18
_RAISED_SPAWN_Y = 16
_DEFAULT_GOAL_FLOOR = 17
_RAISED_LEDGE_FLOOR = 14
_SHORT_WALL = 3
_DAMAGE_NONE = 0
_DAMAGE_LOW = 1
_DAMAGE_MID = 2


def movement_features(room: Room) -> dict[str, str]:
    cells = {
        (x, y): room.tiles[y * WIDTH + x]
        for y in range(_INNER_TOP, _INNER_BOTTOM)
        for x in range(1, WIDTH - 1)
    }
    walls = [x for (x, y), m in cells.items() if m == STEEL]
    wall_height = max(
        (
            sum(1 for y in range(_INNER_TOP, _INNER_BOTTOM) if cells[(x, y)] == STEEL)
            for x in set(walls)
        ),
        default=0,
    )
    sx, sy = spawn_xy(room)
    raised = sy < _RAISED_SPAWN_Y
    tunnel = any(cells[(x, _INNER_TOP)] == ROCK for x in range(1, WIDTH - 1))
    goal_floor = room.goal.y1 if room.goal else _DEFAULT_GOAL_FLOOR
    ledge_floor = _RAISED_LEDGE_FLOOR if raised else _DEFAULT_GOAL_FLOOR
    if not wall_height:
        wall = "none"
    elif wall_height <= _SHORT_WALL:
        wall = "1-3"
    else:
        wall = "4+"
    return {
        "side": "left" if room.goal and room.goal.x0 < sx else "right",
        "lava": str(any(m == LAVA for m in cells.values())),
        "ledge": str(goal_floor < ledge_floor),
        "tunnel": str(tunnel),
        "wall": wall,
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
            if dmg <= _DAMAGE_NONE:
                bucket = "0"
            elif dmg <= _DAMAGE_LOW:
                bucket = "0-1"
            elif dmg <= _DAMAGE_MID:
                bucket = "1-2"
            else:
                bucket = "2+"
            groups[("damage", bucket)].append(row["is_success"] == "True")
    for (key, value), wins in sorted(groups.items()):
        print(f"  {key:<11}{value:<12} {sum(wins) / len(wins):>5.0%} of {len(wins)}")


def why(run_dir: "Path", last: int = 500) -> int:
    path = run_dir / "episodes.csv"
    if not path.is_file():
        print(f"No episodes.csv in {run_dir}")
        return 1
    rows = read_rows(path)[-last:]
    print(
        f"{run_dir.name}: {len(rows)} episodes; reasons {dict(Counter(r['reason'] for r in rows))}"
    )
    skill_bins(rows)
    legacy_rows = [r for r in rows if (r.get("room") or r.get("room_name") or "").startswith("g")]
    if legacy_rows:
        print("\nGenerated movement rooms (feature breakdown):")
        groups: dict[tuple[str, str], list[bool]] = defaultdict(list)
        for row in legacy_rows:
            name = row.get("room") or row.get("room_name")
            for key, value in movement_features(make_room(*parse_room_name(name))).items():
                groups[(key, value)].append(row["is_success"] == "True")
        for (key, value), wins in sorted(groups.items()):
            print(f"  {key:<7}{value:<6} {sum(wins) / len(wins):>5.0%} of {len(wins)}")
    return 0
