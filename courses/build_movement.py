"""The Movement (+ Liquids) course, drawn by hand. Run this file after changing a drawing:

    uv run python courses/build_movement.py

It writes courses/movement.json (for training), rooms/room-movement_XX.json (for the room
editor) and courses/movement_test.json (unseen rooms, only for testing). Each room is 32 x 20 cells of 8 pixels:

    # steel   . air   ~ water   ! lava   P player   G goal zone (two opposite corners)
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIDTH, HEIGHT = 32, 20
MATERIALS = {"#": "4", "~": "5", "!": "6"}  # EditorModel.materials; anything else is air
REACH_GOAL, SECONDS_30 = 1, 3  # EditorModel.objectives and time_limits

WALL = """
################################
#..............................#
#..............................#
#..............................#
#..............................#
#...............#..............#
#...............#..............#
#...............#..............#
#...............#..............#
#...............#..............#
#...............#..............#
#...............#..............#
#...............#..............#
#...............#..............#
#...............#..........G...#
#...............#..............#
#..P............#..............#
#...............#.............G#
################################
################################
"""

GOAL_ABOVE = """
################################
#..............................#
#.............G................#
#..............................#
#..............................#
#................G.............#
#.......################.......#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#...............P..............#
#..............................#
################################
################################
"""

GOAL_BELOW = """
################################
#..............................#
#..............................#
#...............P..............#
#..............................#
#...########################...#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#.............G................#
#..............................#
#..............................#
#................G.............#
################################
################################
"""

LAVA = """
################################
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..............................#
#..........................G...#
#..............................#
#..P....#!!!!!!!!!!!!!!#.......#
#.......#!!!!!!!!!!!!!!#......G#
################################
################################
"""

LAVA_PILLAR = """
################################
#..............##..............#
#..............##..............#
#..............##..............#
#..............##..............#
#..............##..............#
#..............##..............#
#..............##..............#
#..............##..............#
#..............##..............#
#..............##..............#
#..............................#
#..............................#
#..............................#
#..........................G...#
#..............................#
#..P....#!!!!!!!!!!!!!!#.......#
#.......#!!!!!!!!!!!!!!#......G#
################################
################################
"""

WATER = LAVA.replace("!", "~")


def mirrored(drawing: str) -> str:
    return "\n".join(row[::-1] for row in drawing.split())


ROOMS = [WALL, mirrored(WALL), GOAL_ABOVE, GOAL_BELOW, LAVA, mirrored(LAVA),
         LAVA_PILLAR, mirrored(LAVA_PILLAR), WATER, mirrored(WATER)]


def draw(player: tuple, goal: tuple, *blocks: tuple) -> str:
    """An empty room plus (symbol, left, top, right, bottom) blocks; goal is two corners."""
    cells = [["."] * WIDTH for _ in range(HEIGHT)]
    border = [("#", 0, 0, 31, 0), ("#", 0, 18, 31, 19), ("#", 0, 0, 0, 19), ("#", 31, 0, 31, 19)]
    for symbol, left, top, right, bottom in [*blocks, *border]:
        for y in range(top, bottom + 1):
            cells[y][left:right + 1] = symbol * (right - left + 1)
    for symbol, x, y in [("P", *player), ("G", *goal[:2]), ("G", *goal[2:])]:
        cells[y][x] = symbol
    return "\n".join("".join(row) for row in cells)


# Never train on these. Each is followed by its mirror image in the test course.
TEST_ROOMS = {
    # The training ideas with everything moved.
    "near_wall": draw((7, 16), (25, 14, 29, 17), ("#", 20, 8, 20, 17)),
    "near_above": draw((9, 16), (9, 3, 13, 7), ("#", 4, 8, 18, 8)),
    "near_below": draw((12, 5), (10, 14, 14, 17), ("#", 1, 7, 24, 7)),
    "near_lava": draw((5, 16), (24, 14, 28, 17), ("#", 11, 15, 20, 17), ("!", 12, 15, 19, 17)),
    # Two ideas in one room.
    "mix_wall_lava": draw((3, 16), (26, 14, 30, 17), ("#", 9, 9, 9, 17), ("#", 22, 16, 22, 17),
                          ("!", 10, 16, 21, 17)),
    "mix_pillar_water": draw((3, 16), (26, 14, 30, 17), ("#", 8, 14, 22, 17), ("~", 9, 14, 21, 17),
                             ("#", 15, 1, 16, 9)),
    # New shapes and new arrow directions.
    "new_two_walls": draw((3, 16), (26, 14, 30, 17), ("#", 10, 8, 10, 17), ("#", 20, 1, 20, 11)),
    "new_high_ledge": draw((3, 16), (25, 4, 29, 7), ("#", 22, 8, 30, 8)),
    "new_underwater": draw((3, 7), (14, 15, 18, 17), ("#", 1, 9, 23, 17), ("~", 10, 9, 22, 17)),
    "new_zigzag": draw((3, 4), (26, 14, 30, 17), ("#", 1, 6, 22, 6), ("#", 9, 12, 30, 12)),
}


def encode(drawing: str, name: str) -> str:
    """The room editor's save format (EditorModel.encode)."""
    rows = drawing.split()
    if len(rows) != HEIGHT or any(len(row) != WIDTH for row in rows):
        raise ValueError(f"{name} must be {WIDTH} x {HEIGHT} cells")
    cells = "".join(rows)
    if set(cells) - set("#.~!PG") or cells.count("P") != 1 or cells.count("G") != 2:
        raise ValueError(f"{name} needs one P, two G, and only the symbols listed above")
    corners = [divmod(i, WIDTH) for i, cell in enumerate(cells) if cell == "G"]
    ys, xs = zip(*corners)
    goal = f"{min(xs)},{min(ys)},{max(xs)},{max(ys)}"
    tiles = "".join(MATERIALS.get(cell, "1") for cell in cells)
    return f"NRE2:{cells.index('P') + 1}:{tiles}:{'0' * len(cells)}:{goal}:{REACH_GOAL}:{SECONDS_30}:{name}"


def build() -> dict[str, str]:
    return {f"movement_{i:02d}": encode(drawing, f"movement_{i:02d}") for i, drawing in enumerate(ROOMS, 1)}


def build_test() -> dict[str, str]:
    drawings = {}
    for name, drawing in TEST_ROOMS.items():
        drawings.update({name: drawing, f"{name}_m": mirrored(drawing)})
    return {name: encode(drawing, name) for name, drawing in drawings.items()}


def files() -> dict[Path, str]:
    """Every generated file and its contents."""
    rooms = build()
    out = {ROOT / "courses" / f"{course}.json": {"room_order": list(drawn), "rooms": list(drawn.values())}
           for course, drawn in (("movement", rooms), ("movement_test", build_test()))}
    out.update({ROOT / "rooms" / f"room-{name}.json": {"rooms": [room]} for name, room in rooms.items()})
    return {path: json.dumps(content, indent=2) + "\n" for path, content in out.items()}


if __name__ == "__main__":
    for path, text in files().items():
        path.write_text(text, encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT))
