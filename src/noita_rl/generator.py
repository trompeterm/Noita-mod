"""Generated training rooms: make_room(track, difficulty, seed) -> Room.

    noita-rl room movement 0.5 --seed 3          # print a room as text
    noita-rl room movement 0.5 --count 6         # several seeds side by side

The curriculum asks for rooms by (track, difficulty, seed) instead of from a fixed list.
The same three values always give the same room, in any process (the RNG is seeded from
a string, not Python's salted hash()). Difficulty runs from 0 (easiest) to 1 (hardest)
and sets which obstacles may appear and how big they are; the seed picks the layout
within that, including the direction: the goal is on the left or the right with equal
chance at every difficulty.

Tracks:
  movement   reach the goal: walls to jump or levitate over, low tunnels, lava pits,
             a goal up on a ledge. 30 s per attempt.

Generated rooms never equal a benchmark room (noita_rl.benchmark), so the benchmark stays
held out. Their difficulty is a design knob, not a measured scale: how hard a room really
is shows up in the logged outcomes.
"""

from __future__ import annotations

import argparse
import random
from collections.abc import Callable
from pathlib import Path

from noita_rl.provision import AIR, HEIGHT, STEEL, WIDTH, Room

ROCK, LAVA = 2, 6  # EditorModel.materials (1-based)
MAX_SEED = 999_999_999  # keeps names within the mod's 24 characters
FLOOR = 17  # the lowest air row of an empty room (rows 18-19 are the steel floor)


def problem(room: Room) -> str | None:
    """Python port of EditorModel.problem for reach-goal rooms: None if playable."""
    sx, sy = room.spawn
    if not (0 <= sx < WIDTH and 1 <= sy < HEIGHT):
        return "spawn outside the room"
    if room.tiles[sy * WIDTH + sx] != AIR or room.tiles[(sy - 1) * WIDTH + sx] != AIR:
        return "Player spawn needs air in its cell and the cell above."
    if room.objective == "reach_goal":
        if room.goal is None:
            return "Reach goal needs a goal zone."
        x0, y0, x1, y1 = room.goal
        if not (0 <= x0 <= x1 < WIDTH and 0 <= y0 <= y1 < HEIGHT):
            return "goal outside the room"
        if x0 <= sx <= x1 and y0 <= sy <= y1:
            return "Player spawn is inside the goal zone."
    return None


def _fill(room: Room, x0: int, y0: int, x1: int, y1: int, material: int) -> None:
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            room.set(x, y, material)


def mirror(room: Room, name: str | None = None) -> Room:
    """The room flipped left to right."""
    flipped = Room(name or room.name, objective=room.objective, seconds=room.seconds)
    flipped.tiles = [room.tiles[y * WIDTH + WIDTH - 1 - x] for y in range(HEIGHT) for x in range(WIDTH)]
    flipped.spawn = (WIDTH - 1 - room.spawn[0], room.spawn[1])
    if room.goal:
        x0, y0, x1, y1 = room.goal
        flipped.goal = (WIDTH - 1 - x1, y0, WIDTH - 1 - x0, y1)
    return flipped


def _layout(room: Room) -> tuple:
    return tuple(room.tiles), room.spawn, room.goal, room.objective, room.seconds


def _ramp(d: float, start: float, end: float = 1.0) -> float:
    """0 below start, rising linearly to 1 at end."""
    return min(1.0, max(0.0, (d - start) / (end - start)))


def movement_room(d: float, rng: random.Random, name: str) -> Room:
    """Rightward layout, mirrored half the time. Obstacles unlock with difficulty:

    d >= 0.1  walls (1 cell high at 0.1, up to 9 at 1.0: above ~3 needs levitation)
    d >= 0.2  low tunnels (a 3-cell-high passage)
    d >= 0.4  lava pits in a raised floor (3 cells wide at 0.4, up to 8)
    d >= 0.5  the goal on a ledge (2 cells high at 0.5, up to 8)
    The goal moves from near the spawn (d = 0) to the far end of the room (d >= 0.35), and
    the number of obstacles grows from 0 (d < 0.1) to 3 (d >= 0.8).
    """
    room = Room(name)
    kinds = ["wall"] + (["tunnel"] if d >= 0.2 else []) + (["pit"] if d >= 0.4 else [])
    count = 0 if d < 0.1 else 1 if d < 0.5 else 2 if d < 0.8 else 3
    picks = [rng.choice(kinds) for _ in range(count)]
    floor = FLOOR - 3 if "pit" in picks else FLOOR  # pits need a raised floor to sink into
    if floor != FLOOR:
        _fill(room, 1, floor + 1, WIDTH - 2, FLOOR, ROCK)
    spawn_x = 3
    room.spawn = (spawn_x, floor - 1)

    ledge = 0
    if d >= 0.5 and rng.random() < 0.5 + 0.5 * _ramp(d, 0.5):
        ledge = min(8, round(2 + 6 * _ramp(d, 0.5)) + rng.randint(-1, 0))
    reach = _ramp(d, 0.0, 0.35)
    goal_x0 = min(WIDTH - 5, round(8 + reach * 19) + rng.randint(-1, 1))
    goal_x1 = goal_x0 + 3
    ledge_x0 = goal_x0
    if ledge:
        ledge_x0 = goal_x0 - rng.randint(0, 2)
        _fill(room, ledge_x0, floor - ledge + 1, WIDTH - 2, floor, ROCK)
    goal_floor = floor - ledge
    room.goal = (goal_x0, goal_floor - 3, goal_x1, goal_floor)

    # Obstacles share the corridor between the spawn and the goal (or its ledge).
    # Each gets its own stretch, inset so neighbours keep a gap to rise or land in: 2 cells
    # around walls and pits, 3 around tunnels (a wall right at a tunnel's exit can't be climbed).
    lo, hi = spawn_x + 3, ledge_x0 - 2
    picks = picks[:max(0, (hi - lo + 1) // 7)]
    if picks:
        span = (hi - lo + 1) / len(picks)
        for i, kind in enumerate(picks):
            inset = 2 if kind == "tunnel" else 1
            a, b = round(lo + i * span) + inset, round(lo + (i + 1) * span) - 1 - inset
            if kind == "wall":
                height = max(1, min(9, round(1 + 8 * _ramp(d, 0.1)) + rng.randint(-1, 1)))
                width = rng.randint(1, 3)
                x = rng.randint(a, max(a, b - width + 1))
                _fill(room, x, floor - height + 1, min(b, x + width - 1), floor, STEEL)
            elif kind == "tunnel":
                length = min(b - a + 1, 4 + round(8 * _ramp(d, 0.2)) + rng.randint(0, 2))
                x = rng.randint(a, b - length + 1)
                _fill(room, x, 1, x + length - 1, floor - 3, ROCK)
            else:  # a lava pit sunk into the raised floor
                width = min(b - a + 1, round(3 + 5 * _ramp(d, 0.4)) + rng.randint(-1, 0))
                x = rng.randint(a, b - width + 1)
                _fill(room, x, floor + 1, x + width - 1, FLOOR, LAVA)
    return room


TRACKS: dict[str, Callable[[float, random.Random, str], Room]] = {"movement": movement_room}
TRACK_CODES = {"movement": "mv"}


def room_name(track: str, difficulty: float, seed: int) -> str:
    return f"g{TRACK_CODES[track]}_d{round(difficulty * 100):03d}_s{seed}"


def parse_room_name(name: str) -> tuple[str, float, int]:
    """(track, difficulty, seed) back from a generated room's name (difficulty to 0.01)."""
    import re

    match = re.fullmatch(r"g([a-z]+)_d(\d{3})_s(\d+)", name)
    tracks = {code: track for track, code in TRACK_CODES.items()}
    if not match or match[1] not in tracks:
        raise ValueError(f"{name!r} is not a generated room name")
    return tracks[match[1]], int(match[2]) / 100, int(match[3])


def make_room(track: str, difficulty: float, seed: int) -> Room:
    """A playable room for `track` at `difficulty` (0..1); the same arguments give the same room."""
    if track not in TRACKS:
        raise ValueError(f"Unknown track {track!r}. Available: {', '.join(sorted(TRACKS))}")
    if not 0.0 <= difficulty <= 1.0:
        raise ValueError("difficulty must be in [0, 1]")
    if not 0 <= seed <= MAX_SEED:
        raise ValueError(f"seed must be in 0..{MAX_SEED}")
    from noita_rl.benchmark import SUITES  # never hand out a held-out benchmark room

    held_out = {_layout(bench.room) for build in SUITES.values() for bench in build()}
    name = room_name(track, difficulty, seed)
    rng = random.Random(f"{track}:{difficulty!r}:{seed}")
    for _ in range(100):
        room = TRACKS[track](difficulty, rng, name)
        if rng.random() < 0.5:
            room = mirror(room, name)
        if _layout(room) not in held_out and problem(room) is None:
            return room
    raise RuntimeError(f"Could not generate a {track} room at difficulty {difficulty} (seed {seed})")


SYMBOLS = {1: " ", 2: "#", 3: "w", 4: "=", 5: "~", 6: "^", 7: "s", 8: "$"}


def render(room: Room) -> list[str]:
    """The room as text: = steel, # rock, ^ lava, P spawn, G goal (over air)."""
    rows = []
    for y in range(HEIGHT):
        row = []
        for x in range(WIDTH):
            cell = SYMBOLS.get(room.tiles[y * WIDTH + x], "?")
            if (x, y) == room.spawn:
                cell = "P"
            elif cell == " " and room.goal and room.goal[0] <= x <= room.goal[2] and room.goal[1] <= y <= room.goal[3]:
                cell = "G"
            row.append(cell)
        rows.append("".join(row))
    return rows


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("track", choices=sorted(TRACKS))
    parser.add_argument("difficulty", type=float, help="0 (easiest) .. 1 (hardest)")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--count", type=int, default=1, help="Show this many seeds, from --seed on")
    parser.add_argument("--blueprint", action="store_true", help="Also print each room's NRE2 blueprint")
    parser.add_argument("--check", action="store_true",
                        help="Play each room in headless Noita with the scripted policies (needs "
                             "NOITA_GAME_DIR and NOITA_WORKDIR) and report which solve it")
    parser.add_argument("--difficulties", help="With --check: comma-separated difficulties instead of one")
    parser.add_argument("--names", help="Exactly these generated rooms, e.g. gmv_d060_s14,gmv_d090_s1")
    parser.add_argument("--jobs", type=int, default=1, help="With --check: games in parallel")
    parser.add_argument("--output", help="With --check: write the results as JSON")
    parser.set_defaults(func=run)


def _check_worker(job: tuple[int, list[str]]) -> list[dict]:
    """Play rooms (NRE2 blueprints, one course) with the scripted policies, the goal's way."""
    from noita_rl.benchmark import play, scripted_policies
    from noita_rl.envs import make_env

    index, blueprints = job
    rooms = [_decode_layout(text) for text in blueprints]
    env = make_env("noita-headless", {"index": index, "course": blueprints})
    policies = scripted_policies()
    results = []
    try:
        for number, room in enumerate(rooms, start=1):
            side = "left" if room["goal_x"] < room["spawn_x"] else "right"
            outcome = {"room": room["name"], "solved_by": None, "tried": []}
            for policy in (p for p in policies if p.name.endswith("_" + side)):
                result = play(env, policy, number, explore=False)
                outcome["tried"].append({"policy": policy.name, "reason": result["reason"],
                                         "seconds": round(result["seconds"], 2)})
                if result["success"]:
                    outcome["solved_by"] = policy.name
                    break
            results.append(outcome)
            print(f"{outcome['room']}: {outcome['solved_by'] or 'UNSOLVED'}", flush=True)
    finally:
        env.close()
    return results


def _decode_layout(text: str) -> dict:
    """Spawn x, goal x and name from an NRE2 blueprint."""
    parts = text.split(":")
    spawn = int(parts[1]) - 1
    return {"name": parts[-1], "spawn_x": spawn % WIDTH, "goal_x": int(parts[4].split(",")[0])}


def check(rooms: list[Room], jobs: int) -> list[dict]:
    """Which scripted policy solves each room in the real game (None: none of them)."""
    from multiprocessing import Pool

    from noita_rl.benchmark import MAX_COURSE

    per_game = min(MAX_COURSE, max(1, -(-len(rooms) // max(1, jobs))))
    chunks = [(i, [r.encode() for r in rooms[start:start + per_game]])
              for i, start in enumerate(range(0, len(rooms), per_game))]
    with Pool(len(chunks)) as pool:
        return [row for rows in pool.map(_check_worker, chunks) for row in rows]


def run(args: argparse.Namespace) -> int:
    if args.check:
        import json

        if args.names:
            rooms = [make_room(*parse_room_name(name)) for name in args.names.split(",")]
        else:
            levels = [float(d) for d in args.difficulties.split(",")] if args.difficulties else [args.difficulty]
            rooms = [make_room(args.track, d, args.seed + i) for d in levels for i in range(max(1, args.count))]
        results = check(rooms, args.jobs)
        by_level: dict[str, list[bool]] = {}
        for room, row in zip(rooms, results):
            row["difficulty"] = parse_room_name(room.name)[1]
            by_level.setdefault(f"{row['difficulty']:.2f}", []).append(row["solved_by"] is not None)
        for level, solved in sorted(by_level.items()):
            print(f"difficulty {level}: {sum(solved)}/{len(solved)} solved by a scripted policy", flush=True)
        if args.output:
            Path(args.output).write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        return 0
    if args.names:
        rooms = [make_room(*parse_room_name(name)) for name in args.names.split(",")]
    else:
        rooms = [make_room(args.track, args.difficulty, args.seed + i) for i in range(max(1, args.count))]
    for start in range(0, len(rooms), 3):  # three rooms side by side
        group = rooms[start:start + 3]
        print("   ".join(f"{r.name:<{WIDTH}}" for r in group))
        for lines in zip(*(render(r) for r in group)):
            print("   ".join(lines))
        if args.blueprint:
            for r in group:
                print(r.encode())
        print()
    return 0
