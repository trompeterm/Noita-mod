import re
from dataclasses import dataclass
from enum import IntEnum

EDITOR_W, EDITOR_H = 32, 20
TIME_LIMITS = (10, 20, 30, 60, 120, 180, 300)
OBJECTIVE_NAMES = ("reach_goal", "kill_all", "collect_gold", "survive")


class Material(IntEnum):
    AIR = 1
    ROCK = 2
    WOOD = 3
    STEEL = 4
    WATER = 5
    LAVA = 6
    SNOW = 7
    GOLD = 8


class EntityKind(IntEnum):
    NONE = 0
    SLIME = 1
    ZOMBIE = 2
    GOLD = 3


class Objective(IntEnum):
    REACH_GOAL = 1
    KILL_ALL = 2
    COLLECT_GOLD = 3
    SURVIVE = 4


@dataclass
class Goal:
    x0: int
    y0: int
    x1: int
    y1: int


@dataclass
class Room:
    width: int
    height: int
    tiles: list[int]
    objects: dict[int, int]
    spawn: int
    objective: Objective
    time: int
    name: str
    goal: Goal | None = None

    def cell_count(self) -> int:
        return self.width * self.height


_NRE2 = re.compile(r"^NRE2:(\d+):([1-8]+):([0-3]+):([\d,\-]+):(\d):(\d):([a-z][a-z0-9_]*)$")
_NRE3 = re.compile(
    r"^NRE3:(\d+):(\d+):(\d+):([1-8]+):([0-3]+):([\d,\-]+):(\d):(\d):([a-z][a-z0-9_]*)$"
)


_GOAL_FIELD_COUNT = 4


def _goal_from_text(text: str, width: int, height: int) -> Goal | None:
    if text == "-":
        return None
    parts = text.split(",")
    if len(parts) != _GOAL_FIELD_COUNT:
        msg = f"bad goal {text!r}"
        raise ValueError(msg)
    x0, y0, x1, y1 = (int(p) for p in parts)
    if x1 < x0 or y1 < y0 or x1 >= width or y1 >= height:
        msg = f"goal out of bounds: {text}"
        raise ValueError(msg)
    return Goal(x0, y0, x1, y1)


def _decode_grid(
    spawn_s: str, tiles: str, objects: str, width: int, height: int
) -> tuple[int, list[int], dict[int, int]]:
    n = width * height
    if len(tiles) != n or len(objects) != n:
        msg = "grid length mismatch"
        raise ValueError(msg)
    spawn = int(spawn_s)
    if spawn < 1 or spawn > n:
        msg = "spawn out of range"
        raise ValueError(msg)
    tile_list = [int(c) for c in tiles]
    obj: dict[int, int] = {}
    for i, ch in enumerate(objects, start=1):
        v = int(ch)
        if v != 0:
            obj[i] = v
    return spawn, tile_list, obj


def decode(text: str) -> Room:
    m3 = _NRE3.match(text)
    if m3:
        w, h = int(m3.group(1)), int(m3.group(2))
        spawn, tile_list, obj = _decode_grid(m3.group(3), m3.group(4), m3.group(5), w, h)
        goal = _goal_from_text(m3.group(6), w, h)
        objective = Objective(int(m3.group(7)))
        time_idx = int(m3.group(8))
        name = m3.group(9)
        return Room(w, h, tile_list, obj, spawn, objective, time_idx, name, goal)
    m2 = _NRE2.match(text)
    if m2:
        spawn, tile_list, obj = _decode_grid(
            m2.group(1), m2.group(2), m2.group(3), EDITOR_W, EDITOR_H
        )
        goal = _goal_from_text(m2.group(4), EDITOR_W, EDITOR_H)
        return Room(
            EDITOR_W,
            EDITOR_H,
            tile_list,
            obj,
            spawn,
            Objective(int(m2.group(5))),
            int(m2.group(6)),
            m2.group(7),
            goal,
        )
    msg = "expected NRE2 or NRE3 blueprint"
    raise ValueError(msg)


def encode(room: Room) -> str:
    n = room.cell_count()
    if len(room.tiles) != n:
        msg = "tiles length mismatch"
        raise ValueError(msg)
    tiles = "".join(str(t) for t in room.tiles)
    objects = ["0"] * n
    for i, kind in room.objects.items():
        objects[i - 1] = str(kind)
    goal = (
        "-" if room.goal is None else f"{room.goal.x0},{room.goal.y0},{room.goal.x1},{room.goal.y1}"
    )
    tail = f"{tiles}:{''.join(objects)}:{goal}:{int(room.objective)}:{room.time}:{room.name}"
    if room.width == EDITOR_W and room.height == EDITOR_H:
        return f"NRE2:{room.spawn}:{tail}"
    return f"NRE3:{room.width}:{room.height}:{room.spawn}:{tail}"


def problem(room: Room) -> str | None:
    w = room.width
    spawn = room.spawn
    if (
        room.tiles[spawn - 1] != Material.AIR
        or spawn <= w
        or room.tiles[spawn - 1 - w] != Material.AIR
    ):
        return "Player spawn needs air in its cell and the cell above."
    enemies = sum(
        1 for k in room.objects.values() if k in (int(EntityKind.SLIME), int(EntityKind.ZOMBIE))
    )
    gold = sum(1 for k in room.objects.values() if k == int(EntityKind.GOLD))
    if room.objective is Objective.REACH_GOAL:
        if room.goal is None:
            return "Reach goal needs a goal zone."
        if _in_goal(room, spawn):
            return "Player spawn is inside the goal zone."
    elif room.objective is Objective.KILL_ALL and enemies == 0:
        return "Kill all enemies needs at least one enemy."
    elif room.objective is Objective.COLLECT_GOLD and gold == 0:
        return "Collect all gold needs at least one gold pickup."
    return None


def _in_goal(room: Room, index: int) -> bool:
    if room.goal is None:
        return False
    x = (index - 1) % room.width
    y = (index - 1) // room.width
    g = room.goal
    return g.x0 <= x <= g.x1 and g.y0 <= y <= g.y1


def time_limit_seconds(time_idx: int) -> int:
    if time_idx < 1 or time_idx > len(TIME_LIMITS):
        msg = f"time index {time_idx} out of range"
        raise ValueError(msg)
    return TIME_LIMITS[time_idx - 1]


def difficulty_size(difficulty: int) -> tuple[int, int]:
    sizes = ((32, 20), (64, 40), (96, 48), (128, 64))
    d = max(0, min(difficulty, len(sizes) - 1))
    return sizes[d]
