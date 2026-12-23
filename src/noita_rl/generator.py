import random
import re
from typing import TYPE_CHECKING

from noita_rl.catalog.nre3 import (
    EDITOR_H,
    EDITOR_W,
    Goal,
    Material,
    Objective,
    Room,
    encode,
    problem,
)

if TYPE_CHECKING:
    from collections.abc import Callable

AIR = int(Material.AIR)
ROCK = int(Material.ROCK)
STEEL = int(Material.STEEL)
LAVA = int(Material.LAVA)
WIDTH, HEIGHT = EDITOR_W, EDITOR_H
MAX_SEED = 999_999_999
FLOOR = 17
_TUNNEL_FROM = 0.2
_PIT_FROM = 0.4
_COUNT_ZERO = 0.1
_COUNT_ONE = 0.5
_COUNT_TWO = 0.8
_LEDGE_FROM = 0.5
_MIRROR_P = 0.5
_HOLD_TRIES = 100


def editor_box(
    name: str,
    *,
    spawn: tuple[int, int] = (3, 16),
    goal: tuple[int, int, int, int] | None = (27, 14, 30, 17),
    objective: Objective = Objective.REACH_GOAL,
    time: int = 3,
) -> Room:
    tiles = [
        STEEL if x in (0, WIDTH - 1) or y == 0 or y >= HEIGHT - 2 else AIR
        for y in range(HEIGHT)
        for x in range(WIDTH)
    ]
    spawn_i = spawn[1] * WIDTH + spawn[0] + 1
    goal_box = None if goal is None else Goal(*goal)
    return Room(WIDTH, HEIGHT, tiles, {}, spawn_i, objective, time, name, goal_box)


def set_cell(room: Room, x: int, y: int, material: int) -> None:
    room.tiles[y * room.width + x] = material


def spawn_xy(room: Room) -> tuple[int, int]:
    return (room.spawn - 1) % room.width, (room.spawn - 1) // room.width


def fill(room: Room, x0: int, y0: int, x1: int, y1: int, material: int) -> None:  # noqa: PLR0913, PLR0917
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            set_cell(room, x, y, material)


def mirror(room: Room, name: str | None = None) -> Room:
    flipped = editor_box(
        name or room.name, spawn=(0, 0), goal=None, objective=room.objective, time=room.time
    )
    flipped.tiles = [
        room.tiles[y * WIDTH + WIDTH - 1 - x] for y in range(HEIGHT) for x in range(WIDTH)
    ]
    sx, sy = spawn_xy(room)
    flipped.spawn = sy * WIDTH + (WIDTH - 1 - sx) + 1
    if room.goal:
        g = room.goal
        flipped.goal = Goal(WIDTH - 1 - g.x1, g.y0, WIDTH - 1 - g.x0, g.y1)
    return flipped


def layout_key(room: Room) -> tuple:
    return (
        tuple(room.tiles),
        room.spawn,
        None if room.goal is None else (room.goal.x0, room.goal.y0, room.goal.x1, room.goal.y1),
        int(room.objective),
        room.time,
    )


def _ramp(d: float, start: float, end: float = 1.0) -> float:
    return min(1.0, max(0.0, (d - start) / (end - start)))


def movement_room(d: float, rng: random.Random, name: str) -> Room:
    room = editor_box(name)
    kinds = (
        ["wall"] + (["tunnel"] if d >= _TUNNEL_FROM else []) + (["pit"] if d >= _PIT_FROM else [])
    )
    count = 0 if d < _COUNT_ZERO else 1 if d < _COUNT_ONE else 2 if d < _COUNT_TWO else 3
    picks = [rng.choice(kinds) for _ in range(count)]
    floor = FLOOR - 3 if "pit" in picks else FLOOR
    if floor != FLOOR:
        fill(room, 1, floor + 1, WIDTH - 2, FLOOR, ROCK)
    spawn_x = 3
    room.spawn = (floor - 1) * WIDTH + spawn_x + 1

    ledge = 0
    if d >= _LEDGE_FROM and rng.random() < 0.5 + 0.5 * _ramp(d, 0.5):
        ledge = min(8, round(2 + 6 * _ramp(d, 0.5)) + rng.randint(-1, 0))
    reach = _ramp(d, 0.0, 0.35)
    goal_x0 = min(WIDTH - 5, round(8 + reach * 19) + rng.randint(-1, 1))
    goal_x1 = goal_x0 + 3
    ledge_x0 = goal_x0
    if ledge:
        ledge_x0 = goal_x0 - rng.randint(0, 2)
        fill(room, ledge_x0, floor - ledge + 1, WIDTH - 2, floor, ROCK)
    goal_floor = floor - ledge
    room.goal = Goal(goal_x0, goal_floor - 3, goal_x1, goal_floor)

    lo, hi = spawn_x + 3, ledge_x0 - 2
    picks = picks[: max(0, (hi - lo + 1) // 7)]
    if picks:
        span = (hi - lo + 1) / len(picks)
        for i, kind in enumerate(picks):
            inset = 2 if kind == "tunnel" else 1
            a, b = round(lo + i * span) + inset, round(lo + (i + 1) * span) - 1 - inset
            if kind == "wall":
                height = max(1, min(9, round(1 + 8 * _ramp(d, 0.1)) + rng.randint(-1, 1)))
                width = rng.randint(1, 3)
                x = rng.randint(a, max(a, b - width + 1))
                fill(room, x, floor - height + 1, min(b, x + width - 1), floor, STEEL)
            elif kind == "tunnel":
                length = min(b - a + 1, 4 + round(8 * _ramp(d, 0.2)) + rng.randint(0, 2))
                x = rng.randint(a, b - length + 1)
                fill(room, x, 1, x + length - 1, floor - 3, ROCK)
            else:
                width = min(b - a + 1, round(3 + 5 * _ramp(d, 0.4)) + rng.randint(-1, 0))
                x = rng.randint(a, b - width + 1)
                fill(room, x, floor + 1, x + width - 1, FLOOR, LAVA)
    return room


TRACKS: dict[str, "Callable[[float, random.Random, str], Room]"] = {"movement": movement_room}
TRACK_CODES = {"movement": "mv"}


def room_name(track: str, difficulty: float, seed: int) -> str:
    return f"g{TRACK_CODES[track]}_d{round(difficulty * 100):03d}_s{seed}"


def parse_room_name(name: str) -> tuple[str, float, int]:
    match = re.fullmatch(r"g([a-z]+)_d(\d{3})_s(\d+)", name)
    tracks = {code: track for track, code in TRACK_CODES.items()}
    if not match or match[1] not in tracks:
        msg = f"{name!r} is not a generated room name"
        raise ValueError(msg)
    return tracks[match[1]], int(match[2]) / 100, int(match[3])


def facing_left(name: str) -> Room:
    return editor_box(name, spawn=(28, 16), goal=(1, 14, 4, 17))


def step_room() -> Room:
    room = editor_box("step")
    fill(room, 14, 16, 15, 17, STEEL)
    return room


def movement_v1_rooms() -> list[Room]:
    tunnel = editor_box("mv_tunnel")
    fill(tunnel, 10, 1, 21, 14, ROCK)
    wall3 = editor_box("mv_wall3")
    fill(wall3, 15, 15, 16, 17, STEEL)
    wall3_left = facing_left("mv_wall3_left")
    fill(wall3_left, 15, 15, 16, 17, STEEL)
    lava_gap = editor_box("mv_lava_gap", spawn=(3, 14), goal=(27, 11, 30, 14))
    fill(lava_gap, 1, 15, 30, 17, ROCK)
    fill(lava_gap, 13, 15, 17, 17, LAVA)
    ledge = editor_box("mv_ledge", goal=(26, 9, 30, 11))
    fill(ledge, 23, 12, 30, 17, ROCK)
    wall7 = editor_box("mv_wall7")
    fill(wall7, 15, 11, 16, 17, STEEL)
    return [
        editor_box("flat"),
        step_room(),
        facing_left("mv_left"),
        tunnel,
        wall3,
        wall3_left,
        lava_gap,
        ledge,
        wall7,
    ]


def make_room(track: str, difficulty: float, seed: int) -> Room:
    if track not in TRACKS:
        msg = f"Unknown track {track!r}. Available: {', '.join(sorted(TRACKS))}"
        raise ValueError(msg)
    if not 0.0 <= difficulty <= 1.0:
        msg = "difficulty must be in [0, 1]"
        raise ValueError(msg)
    if not 0 <= seed <= MAX_SEED:
        msg = f"seed must be in 0..{MAX_SEED}"
        raise ValueError(msg)
    held_out = {layout_key(room) for room in movement_v1_rooms()}
    name = room_name(track, difficulty, seed)
    rng = random.Random(f"{track}:{difficulty!r}:{seed}")
    for _ in range(_HOLD_TRIES):
        room = TRACKS[track](difficulty, rng, name)
        if rng.random() < _MIRROR_P:
            room = mirror(room, name)
        if layout_key(room) not in held_out and problem(room) is None:
            return room
    msg = f"Could not generate a {track} room at difficulty {difficulty} (seed {seed})"
    raise RuntimeError(msg)


SYMBOLS = {1: " ", 2: "#", 3: "w", 4: "=", 5: "~", 6: "^", 7: "s", 8: "$"}


def render(room: Room) -> list[str]:
    rows = []
    sx, sy = spawn_xy(room)
    for y in range(HEIGHT):
        row = []
        for x in range(WIDTH):
            cell = SYMBOLS.get(room.tiles[y * WIDTH + x], "?")
            if (x, y) == (sx, sy):
                cell = "P"
            elif (
                cell == " "
                and room.goal
                and room.goal.x0 <= x <= room.goal.x1
                and room.goal.y0 <= y <= room.goal.y1
            ):
                cell = "G"
            row.append(cell)
        rows.append("".join(row))
    return rows


def blueprint(room: Room) -> str:
    return encode(room)
