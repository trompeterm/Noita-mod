import random
from enum import StrEnum

from noita_rl.catalog.nre3 import (
    EntityKind,
    Goal,
    Material,
    Objective,
    Room,
    difficulty_size,
    encode,
    problem,
)

AIR = int(Material.AIR)
ROCK = int(Material.ROCK)
WOOD = int(Material.WOOD)
SNOW = int(Material.SNOW)
WATER = int(Material.WATER)
LAVA = int(Material.LAVA)

_DIP_CHANCE = 0.2
_ACCENT_WOOD_LO = 0.08
_ACCENT_WOOD_HI = 0.04
_ACCENT_STONE = 0.14
_ALCOVE_UP = 0.55
_ZOMBIE_CHANCE = 0.7
_AREA_CELLS_SMALL = 640
_AREA_CELLS_MED = 2560
_AREA_CELLS_LARGE = 4608
MINE_WIDTH = 88
MINE_DOOR = 78
MINE_TOP = 12
MINE_LEVEL = 10
MINE_GOAL = 4
MINE_TIME = (4, 5, 5, 6)
RANGE_WIDTH = 48
RANGE_HEIGHT = 26
RANGE_TIME = (3, 3, 4, 4)
WAND_SCENES = {"far": ("123", "78"), "group": ("56", "478"), "wall": ("5678", "123")}
WAND_TIME = {"far": 2, "group": 2, "wall": 3}
WAND_ROOF = 6
WAND_FLOOR = 14
_TUNNEL_ROUGH = 0.3
_SURFACE_CHANCE = 0.4
_SURFACE_ROUGH = 0.15
_PIT_WATER = 0.4
_SHAFT_AWAY = 6


class Skill(StrEnum):
    GAP = "gap"
    LAVA = "lava"
    WATER = "water"
    ENEMIES = "enemies"
    GOLD = "gold"
    MINE = "mine"
    RANGE = "range"
    WAND = "wand"


SKILLS = (Skill.GAP, Skill.LAVA, Skill.WATER, Skill.ENEMIES, Skill.GOLD)
COMPOSE_PAIRS = tuple((a, b) for i, a in enumerate(SKILLS) for b in SKILLS[i + 1 :])

_OBJECTIVE = {
    Skill.GAP: Objective.REACH_GOAL,
    Skill.LAVA: Objective.REACH_GOAL,
    Skill.WATER: Objective.REACH_GOAL,
    Skill.ENEMIES: Objective.KILL_ALL,
    Skill.GOLD: Objective.COLLECT_GOLD,
}


def _hash(x: int, y: int, salt: int) -> float:
    return random.Random((x * 374761393 + y * 668265263 + salt) & 0xFFFFFFFF).random()


def _floor_y(x: int, _width: int, height: int, salt: int) -> int:
    wave = int((_hash(x, 0, salt) - 0.5) * height * 0.22)
    dip = int(_hash(x, 7, salt) * height * 0.1) if _hash(x, 8, salt) < _DIP_CHANCE else 0
    y = int(height * 0.68) + wave + dip
    return max(height // 2, min(height - 4, y))


def _set(tiles: list[int], width: int, height: int, x: int, y: int, material: int) -> None:
    if 0 < x < width - 1 and 0 < y < height:
        tiles[y * width + x] = material


def _walkable(floors: list[int]) -> None:
    for x in range(1, len(floors)):
        if floors[x] > floors[x - 1] + 2:
            floors[x] = floors[x - 1] + 2
        elif floors[x] < floors[x - 1] - 3:
            floors[x] = floors[x - 1] - 3


def _carve(width: int, height: int, salt: int, tight: float) -> list[int]:
    tiles = [ROCK] * (width * height)
    floors = [_floor_y(x, width, height, salt) for x in range(width)]
    _walkable(floors)
    head = max(4, int(height * (0.3 - tight * 0.05)))
    for x in range(1, width - 1):
        floor = floors[x]
        jag = int(_hash(x, 1, salt) * head * 0.4)
        if _hash(x, 9, salt) < 0.1 + tight * 0.1:
            jag += head // 3
        ceil = max(2, min(floor - 3, floor - head + jag))
        if _hash(x, 10, salt) < _ACCENT_WOOD_LO:
            ceil = max(2, ceil - 3 - int(tight))
        for y in range(ceil, floor):
            tiles[y * width + x] = AIR
        accent = _hash(x, 3, salt)
        if accent < _ACCENT_WOOD_LO:
            _set(tiles, width, height, x, ceil, WOOD if accent < _ACCENT_WOOD_HI else SNOW)
        elif accent < _ACCENT_STONE:
            _set(tiles, width, height, x, min(height - 1, floor), WOOD)
    _carve_alcoves(tiles, width, height, floors, salt, tight, head)
    return tiles


def _carve_alcoves(
    tiles: list[int],
    width: int,
    height: int,
    floors: list[int],
    salt: int,
    tight: float,
    head: int,
) -> None:
    alcoves = 2 + int(tight * 3)
    for b in range(alcoves):
        x0 = 5 + int(_hash(b, 11, salt) * (width - 12))
        span = 3 + int(_hash(b, 12, salt) * (3 + tight * 2))
        up = _hash(b, 13, salt) < _ALCOVE_UP
        for x in range(x0, min(width - 2, x0 + span)):
            floor = floors[min(x, width - 1)]
            if up:
                for dy in range(1, 4 + int(tight)):
                    _set(tiles, width, height, x, floor - head - dy, AIR)
            else:
                for dy in range(1, 3 + int(tight)):
                    yy = min(height - 2, floor + dy)
                    _set(tiles, width, height, x, yy, AIR)


def _air_floor(tiles: list[int], width: int, height: int) -> list[tuple[int, int]]:
    cells: list[tuple[int, int]] = []
    for y in range(1, height - 1):
        for x in range(1, width - 1):
            i = y * width + x
            if tiles[i] == AIR and tiles[i + width] != AIR:
                cells.append((x, y))
    return cells


def _pocket(tiles: list[int], width: int, height: int, x: int, y: int) -> int:
    x = min(max(2, x), width - 3)
    y = min(max(2, y), height - 3)
    for dx in (-1, 0, 1):
        tiles[y * width + x + dx] = AIR
        tiles[(y - 1) * width + x + dx] = AIR
    tiles[(y + 1) * width + x] = ROCK
    return y * width + x + 1


def _hazard_span(rng: random.Random, width: int, span: int) -> int:
    lo = max(width // 4, 6)
    hi = max(lo + 1, width - 6 - span)
    return rng.randint(lo, hi)


def _overlay_gap(tiles: list[int], width: int, height: int, x0: int, span: int, depth: int) -> None:
    for x in range(x0, min(width - 2, x0 + span)):
        floor = next(
            (
                y
                for y in range(1, height - 1)
                if tiles[y * width + x] == AIR and tiles[(y + 1) * width + x] != AIR
            ),
            height - 4,
        )
        bottom = min(height - 2, floor + max(3, depth))
        for y in range(floor, bottom):
            tiles[y * width + x] = AIR
        tiles[bottom * width + x] = ROCK


def _overlay_pool(
    tiles: list[int], width: int, height: int, x0: int, span: int, material: int, deep: int
) -> None:
    for x in range(x0, min(width - 2, x0 + span)):
        floor = next(
            (y for y in range(height - 2, 1, -1) if tiles[(y - 1) * width + x] == AIR),
            height - 2,
        )
        for d in range(deep):
            yy = min(height - 1, floor + d)
            tiles[yy * width + x] = material
        if floor - 1 > 0:
            tiles[(floor - 1) * width + x] = AIR


def _has_kind(objects: dict[int, int], kinds: tuple[int, ...]) -> bool:
    return any(k in kinds for k in objects.values())


def _place_entities(
    rng: random.Random,
    tiles: list[int],
    objects: dict[int, int],
    width: int,
    height: int,
    kind: EntityKind,
    count: int,
    xmin: int,
    blocked: set[int],
) -> None:
    spots = [(x, y) for x, y in _air_floor(tiles, width, height) if x >= xmin]
    rng.shuffle(spots)
    placed = 0
    for x, y in spots:
        idx = y * width + x + 1
        if idx in blocked or idx in objects:
            continue
        objects[idx] = int(kind)
        blocked.add(idx)
        placed += 1
        if placed >= count:
            return
    x = min(width - 4, max(xmin, width * 2 // 3))
    y = height - 5
    for k in range(count * 8):
        if placed >= count:
            return
        idx = _pocket(tiles, width, height, x - 2 * k, y - k)
        if idx not in blocked:
            objects[idx] = int(kind)
            blocked.add(idx)
            placed += 1


def _hazard_skills(
    rng: random.Random,
    tiles: list[int],
    width: int,
    height: int,
    skills: set[Skill],
    difficulty: int,
    span: int,
) -> None:
    if Skill.GAP in skills:
        pits = 1 + difficulty // 2
        for p in range(pits):
            pit = max(2, span - p)
            _overlay_gap(
                tiles,
                width,
                height,
                _hazard_span(rng, width, pit),
                pit,
                3 + difficulty + p,
            )
    if Skill.LAVA in skills:
        _overlay_pool(
            tiles, width, height, _hazard_span(rng, width, span + 2), span + 2, LAVA, 1 + difficulty
        )
    if Skill.WATER in skills:
        wspan = max(3, span)
        _overlay_pool(
            tiles, width, height, _hazard_span(rng, width, wspan), wspan, WATER, 2 + difficulty // 2
        )


def _spawn_and_goal(
    tiles: list[int],
    width: int,
    height: int,
    objective: Objective,
) -> tuple[int, set[int], Goal | None]:
    floors = _air_floor(tiles, width, height)
    left = [(x, y) for x, y in floors if x < width // 5] or floors
    if left:
        sx, sy = min(left, key=lambda p: p[0])
        spawn = _pocket(tiles, width, height, sx, sy)
    else:
        spawn = _pocket(tiles, width, height, 2, height // 2)
    blocked = {spawn}
    goal = None
    if objective is Objective.REACH_GOAL:
        right = [(x, y) for x, y in _air_floor(tiles, width, height) if x > width * 4 // 5]
        if right:
            gx, gy = max(right, key=lambda p: p[0])
        else:
            gx, gy = width - 4, height // 2
        _pocket(tiles, width, height, gx, gy)
        goal = Goal(max(0, gx - 1), max(0, gy - 1), min(width - 1, gx + 1), gy)
        for x in range(goal.x0, goal.x1 + 1):
            for y in range(goal.y0, goal.y1 + 1):
                blocked.add(y * width + x + 1)
                tiles[y * width + x] = AIR
    return spawn, blocked, goal


def _entity_layout(
    rng: random.Random,
    tiles: list[int],
    objects: dict[int, int],
    width: int,
    height: int,
    skills: set[Skill],
    difficulty: int,
    blocked: set[int],
) -> None:
    n_enemy = 0 if Skill.ENEMIES not in skills else 1 + difficulty * 2
    n_gold = 0 if Skill.GOLD not in skills else 1 + difficulty
    if n_enemy:
        kind = EntityKind.SLIME if rng.random() < _ZOMBIE_CHANCE else EntityKind.ZOMBIE
        _place_entities(rng, tiles, objects, width, height, kind, n_enemy, width // 3, blocked)
        if not _has_kind(objects, (int(EntityKind.SLIME), int(EntityKind.ZOMBIE))):
            idx = _pocket(tiles, width, height, width - 5, height - 5)
            objects[idx] = int(kind)
    if n_gold:
        _place_entities(
            rng, tiles, objects, width, height, EntityKind.GOLD, n_gold, width // 2, blocked
        )
        if not _has_kind(objects, (int(EntityKind.GOLD),)):
            idx = _pocket(tiles, width, height, width - 6, height - 6)
            objects[idx] = int(EntityKind.GOLD)


def build_cave(
    *,
    skill: Skill,
    difficulty: int,
    seed: int,
    second: Skill | None = None,
    name: str | None = None,
) -> Room:
    if skill is Skill.MINE:
        return build_mine(difficulty=difficulty, seed=seed, name=name)
    if skill is Skill.RANGE:
        return build_range(difficulty=difficulty, seed=seed, name=name)
    if skill is Skill.WAND:
        return build_wand(difficulty=difficulty, seed=seed)
    width, height = difficulty_size(difficulty)
    rng = random.Random(seed)
    salt = seed ^ (difficulty << 16) ^ (int.from_bytes(skill.value.encode(), "little") & 0xFFFF)
    tiles = _carve(width, height, salt, tight=difficulty / 3)
    objects: dict[int, int] = {}
    span = 2 + difficulty + rng.randint(0, 1 + difficulty)
    skills: set[Skill] = {skill}
    if second is not None:
        skills.add(second)

    _hazard_skills(rng, tiles, width, height, skills, difficulty, span)
    objective = _OBJECTIVE[skill]
    spawn, blocked, goal = _spawn_and_goal(tiles, width, height, objective)
    _entity_layout(rng, tiles, objects, width, height, skills, difficulty, blocked)

    area = width * height
    if area <= _AREA_CELLS_SMALL:
        time_idx = 3
    elif area <= _AREA_CELLS_MED:
        time_idx = 4
    elif area <= _AREA_CELLS_LARGE:
        time_idx = 5
    else:
        time_idx = 6
    label = name or (
        f"{skill.value}_{second.value}_d{difficulty}_s{seed % 10000}"
        if second
        else f"{skill.value}_d{difficulty}_s{seed % 10000}"
    )
    room = Room(
        width=width,
        height=height,
        tiles=tiles,
        objects=objects,
        spawn=spawn,
        objective=objective,
        time=time_idx,
        name=label[:32],
        goal=goal,
    )
    err = problem(room)
    if err:
        msg = f"{label}: {err}"
        raise ValueError(msg)
    return room


def _dig(tiles: list[int], x0: int, x1: int, y0: int, y1: int, material: int = AIR) -> None:
    for y in range(y0, y1):
        for x in range(x0, x1):
            _set(tiles, MINE_WIDTH, len(tiles) // MINE_WIDTH, x, y, material)


def _dig_tunnel(rng: random.Random, tiles: list[int], x0: int, x1: int, floor: int) -> None:
    roof = floor - rng.randint(4, 7)
    bump = 0
    for x in range(x0, x1):
        if rng.random() < _TUNNEL_ROUGH:
            roof = max(floor - 8, min(floor - 4, roof + rng.choice((-1, 1))))
            bump = rng.randint(0, 1)
        _dig(tiles, x, x + 1, roof, floor - bump)


def build_mine(*, difficulty: int, seed: int, name: str | None = None) -> Room:
    rng = random.Random(seed * 4 + difficulty)
    surface = rng.random() < _SURFACE_CHANCE
    levels = 2 + difficulty
    height = MINE_TOP + levels * MINE_LEVEL + 2
    tiles = [ROCK] * (MINE_WIDTH * height)
    x = rng.randint(20, MINE_WIDTH - 20)
    spawn = (x, MINE_TOP + MINE_LEVEL - 2)
    if surface:
        ground = MINE_TOP
        start = MINE_DOOR - rng.randint(8, 16 + 19 * difficulty)
        for column in range(1, MINE_DOOR + 4):
            if rng.random() < _SURFACE_ROUGH:
                ground = max(MINE_TOP - 3, min(MINE_TOP, ground + rng.choice((-1, 1))))
            _dig(tiles, column, column + 1, 1, ground)
        spawn = (start, MINE_TOP - 4)
        x = MINE_DOOR
        _dig(tiles, x - 2, x + 3, 1, MINE_TOP + MINE_LEVEL - 1)
    for level in range(1, levels + 1):
        floor = MINE_TOP + level * MINE_LEVEL
        left = rng.randint(3, max(3, x - 14))
        right = rng.randint(min(MINE_WIDTH - 3, x + 14), MINE_WIDTH - 3)
        _dig_tunnel(rng, tiles, left, right, floor)
        if level == levels:
            break
        for _ in range(difficulty):
            pit = rng.randint(left, right - 6)
            liquid = rng.random() < _PIT_WATER
            _dig(tiles, pit, pit + rng.randint(3, 6), floor - 1, floor + 4)
            if liquid:
                _dig(tiles, pit, pit + 6, floor + 1, floor + 4, WATER)
        reach = 10 + 14 * difficulty
        shafts = [c for c in range(left + 1, right - 4) if _SHAFT_AWAY <= abs(c - x) <= reach]
        x = rng.choice(shafts)
        width = rng.randint(3, 5)
        _dig(tiles, x, x + width, floor - 1, floor + MINE_LEVEL - 3)
        x += width // 2
    objects: dict[int, int] = {}
    index = _pocket(tiles, MINE_WIDTH, height, *spawn)
    near = {
        y * MINE_WIDTH + column + 1
        for y in range(height)
        for column in range(spawn[0] - 10, spawn[0] + 11)
    }
    for kind, count in (
        (EntityKind.ZOMBIE, difficulty * 2),
        (EntityKind.SLIME, difficulty),
        (EntityKind.GOLD, 2 + difficulty * 2),
    ):
        _place_entities(rng, tiles, objects, MINE_WIDTH, height, kind, count, 1, near | {index})
    goal = Goal(1, height - 2 - MINE_GOAL, MINE_WIDTH - 2, height - 2)
    name = name or f"mine{'top' if surface else ''}_d{difficulty}_s{seed % 10000}"
    room = Room(
        width=MINE_WIDTH,
        height=height,
        tiles=tiles,
        objects=objects,
        spawn=index,
        objective=Objective.REACH_GOAL,
        time=MINE_TIME[difficulty],
        name=name,
        goal=goal,
    )
    err = problem(room)
    if err:
        msg = f"{name}: {err}"
        raise ValueError(msg)
    return room


def build_range(*, difficulty: int, seed: int, name: str | None = None) -> Room:
    rng = random.Random(seed * 4 + difficulty)
    width, height = RANGE_WIDTH, RANGE_HEIGHT
    tiles = [ROCK] * (width * height)
    floor = height - 4
    for x in range(4, width - 4):
        if rng.random() < _TUNNEL_ROUGH:
            floor = max(height - 6, min(height - 3, floor + rng.choice((-1, 1))))
        for y in range(3, floor):
            _set(tiles, width, height, x, y, AIR)
    for _ in range(2 + difficulty):
        left, top = rng.randint(4, width - 14), rng.randint(8, height - 9)
        for x in range(left, left + rng.randint(5, 10)):
            _set(tiles, width, height, x, top, ROCK)
    spawn_x = rng.randint(8, width - 9)
    spawn = _pocket(tiles, width, height, spawn_x, height - 7)
    near = {y * width + x + 1 for y in range(height) for x in range(spawn_x - 5, spawn_x + 6)}
    objects: dict[int, int] = {}
    for _ in range(1 + difficulty):
        kind = rng.choice((EntityKind.ZOMBIE, EntityKind.SLIME))
        _place_entities(rng, tiles, objects, width, height, kind, 1, 1, near)
    room = Room(
        width=width,
        height=height,
        tiles=tiles,
        objects=objects,
        spawn=spawn,
        objective=Objective.KILL_ALL,
        time=RANGE_TIME[difficulty],
        name=name or f"minerange_d{difficulty}_s{seed % 10000}",
    )
    err = problem(room)
    if err:
        msg = f"{room.name}: {err}"
        raise ValueError(msg)
    return room


def build_wand(*, difficulty: int, seed: int, scene: str | None = None) -> Room:
    rng = random.Random(seed * 4 + difficulty)
    scene = scene or rng.choice(tuple(WAND_SCENES))
    kits = [rng.choice(pool) for pool in WAND_SCENES[scene]]
    rng.shuffle(kits)
    width, height = RANGE_WIDTH, RANGE_HEIGHT
    tiles = [ROCK] * (width * height)
    floor = WAND_FLOOR
    floors = []
    for x in range(4, width - 4):
        if rng.random() < _TUNNEL_ROUGH:
            floor = max(WAND_FLOOR - 2, min(WAND_FLOOR, floor + rng.choice((-1, 1))))
        floors.append(floor)
        for y in range(WAND_ROOF, floor):
            _set(tiles, width, height, x, y, AIR)
    side = rng.choice((-1, 1))
    spawn_x = width // 2 - side * rng.randint(8, 14)
    spawn = _pocket(tiles, width, height, spawn_x, floors[spawn_x - 4] - 1)
    objects: dict[int, int] = {}
    goal = None
    if scene == "wall":
        top = WAND_FLOOR + 1 + difficulty + difficulty // 2
        goal = Goal(4, top, width - 5, height - 3)
        for y in range(goal.y0, goal.y1 + 1):
            for x in range(goal.x0, goal.x1 + 1):
                _set(tiles, width, height, x, y, AIR)
    else:
        kind = rng.choice((EntityKind.ZOMBIE, EntityKind.SLIME))
        count, gap = (4 + difficulty, 1) if scene == "group" else (1 + difficulty, 2)
        first = spawn_x + side * rng.randint(11, 14)
        for i in range(count):
            x = first + side * gap * i
            objects[(floors[x - 4] - 1) * width + x + 1] = int(kind)
    room = Room(
        width=width,
        height=height,
        tiles=tiles,
        objects=objects,
        spawn=spawn,
        objective=Objective.REACH_GOAL if goal else Objective.KILL_ALL,
        time=WAND_TIME[scene],
        name=f"minewand_{scene}_d{difficulty}_s{seed % 10000}_k{''.join(kits)}",
        goal=goal,
    )
    err = problem(room)
    if err:
        msg = f"{room.name}: {err}"
        raise ValueError(msg)
    return room


def build_workshop_drill(*, difficulty: int, seed: int) -> Room:
    width, height = difficulty_size(min(difficulty, 1))
    tiles = [ROCK] * (width * height)
    floor = height - 5
    for x in range(1, width - 1):
        for y in range(floor, height - 1):
            _set(tiles, width, height, x, y, ROCK)
    spawn = _pocket(tiles, width, height, 6, floor - 2)
    room = Room(
        width=width,
        height=height,
        tiles=tiles,
        objects={},
        spawn=spawn,
        objective=Objective.SURVIVE,
        time=5,
        name=f"workshop_d{difficulty}_s{seed % 10000}"[:32],
        goal=None,
    )
    err = problem(room)
    if err:
        msg = f"workshop drill: {err}"
        raise ValueError(msg)
    return room


def placeholder() -> str:
    return encode(build_cave(skill=Skill.GAP, difficulty=0, seed=1, name="boot"))


def steel_ratio(tiles: list[int]) -> float:
    if not tiles:
        return 0.0
    return sum(1 for t in tiles if t == int(Material.STEEL)) / len(tiles)


def air_ratio(tiles: list[int]) -> float:
    if not tiles:
        return 0.0
    return sum(1 for t in tiles if t == AIR) / len(tiles)
