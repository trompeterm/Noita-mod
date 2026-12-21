"""Compose a level for a task: make_level(LevelTask(skill, difficulty, seed, ...)) -> Level.

A task names the skill a level teaches (its focus), how hard it is, and how far along the
curriculum is:

    mix          0..1  how much of the other skills the agent already knows gets mixed in:
                       extra segments from terrain skills, gold and enemies from entity skills
    mix_skills         which skills may be mixed in, each with its own difficulty
    natural      0..1  0 = an editor-like steel box; 1 = a rock cave with uneven floors and
                       ceilings, side pockets, varied rock and Mines enemies
    library      0..1  the chance to use a hand-built room (rooms/library.toml) for this
                       skill near this difficulty, alone or as one segment of the level

The same task always gives the same level, in any process. Every level returned passes
Level.problem() and the reachability check (reach.py); the composer retries with new draws
until one does, and fails loudly if none does.

Layout (provisional rows, shifted to fit at the end):

    | spawn zone | segment | connector | segment | ... | goal zone |
      cols 1-4     9-16 cols each                           4-cell goal

Terrain skills build segments with their motifs (skills.py); entity skills add gold and
enemies across segments. The spawn is on the left; half the levels are mirrored, so the
goal is on either side as often (an agent trained on one direction learns only that one).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from noita_rl.levels.catalog import Catalog, load_catalog
from noita_rl.levels.level import Entity, Level
from noita_rl.levels.reach import check
from noita_rl.levels.skills import CODES, GOLD, SKILLS, Builder, ramp

MAX_SEED = 999_999_999
MIN_COLS, MAX_COLS, MAX_ROWS = 32, 96, 64
AREA_FROM = 0.9  # from this difficulty on, levels are pieces of Noita's real Mines (levels.biome)
SPAWN_COL, LEAD = 3, 4  # spawn column; columns before the first segment (after the wall)
GOAL_W = 4


@dataclass(frozen=True)
class LevelTask:
    skill: str
    difficulty: float
    seed: int
    mix: float = 0.0
    mix_skills: tuple[tuple[str, float], ...] = ()
    natural: float = 0.0
    library: float = 0.0
    library_path: str = ""  # "" = the repository's rooms/library.toml

    def validate(self) -> LevelTask:
        if self.skill not in SKILLS and self.skill != "library":
            raise ValueError(f"Unknown skill {self.skill!r}. Available: {', '.join(SKILLS)}")
        for name, value in (("difficulty", self.difficulty), ("mix", self.mix), ("natural", self.natural),
                            ("library", self.library)):
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be in [0, 1], got {value}")
        if not 0 <= self.seed <= MAX_SEED:
            raise ValueError(f"seed must be in 0..{MAX_SEED}")
        for name, _ in self.mix_skills:
            if name not in SKILLS:
                raise ValueError(f"Unknown mix skill {name!r}")
        return self


def level_name(task: LevelTask) -> str:
    return (f"sk_{CODES.get(task.skill, 'xx')}_d{round(task.difficulty * 100):03d}_m{round(task.mix * 100):03d}"
            f"_n{round(task.natural * 100):03d}_s{task.seed}")


def make_level(task: LevelTask, catalog: Catalog | None = None, attempts: int = 60) -> Level:
    """A playable level for `task`; the same task gives the same level. The player starts
    with one of the inventories a new game of Noita can start with (levels.inventory)."""
    from noita_rl.levels.inventory import starting_inventory

    level = _make_level(task, catalog, attempts)
    level.wands, level.potions = starting_inventory(random.Random(f"inventory:{level.name}"))
    return level


def _make_level(task: LevelTask, catalog: Catalog | None, attempts: int) -> Level:
    task.validate()
    catalog = catalog or load_catalog()
    if task.difficulty >= AREA_FROM:
        from noita_rl.levels.biome import load_biome, make_area

        biome = load_biome()
        if biome is not None:
            return make_area(task, biome, catalog)
    rng = random.Random(f"skills:{task.skill}:{task.difficulty!r}:{task.seed}:{task.mix!r}:"
                        f"{sorted(task.mix_skills)!r}:{task.natural!r}:{task.library!r}")
    held_out = _benchmark_layouts()
    reasons: dict[str, int] = {}
    for _ in range(attempts):
        level = _compose(task, rng, catalog)
        issue = level.problem()
        if issue is None:
            reach = check(level, catalog)
            if not reach.ok:
                issue = "unreachable " + ",".join(reach.unmet)
            elif level.rows > MAX_ROWS:
                issue = "too tall"
            elif (level.cols, level.rows) == (32, 20) and _layout(level) in held_out:
                issue = "a benchmark room"
            else:
                level.seconds = _seconds(level, task, reach.goal_steps)
                level.meta.update(reach=reach.features(), max_rise=reach.max_rise)
                return level
        reasons[issue] = reasons.get(issue, 0) + 1
    raise RuntimeError(f"No playable level for {task} in {attempts} attempts: {reasons}")


# ----- planning ---------------------------------------------------------------------------------


@dataclass
class _Segment:
    skill: str
    difficulty: float
    width: int
    room: Level | None = None  # a hand-built room used as this segment


def _plan(task: LevelTask, rng: random.Random) -> tuple[list[_Segment], list[tuple[str, float]]]:
    """Segments in order, and the entity skills to overlay (with difficulties)."""
    skill, d, m, n = SKILLS[task.skill], task.difficulty, task.mix, task.natural
    terrain_mix = [(s, dd) for s, dd in task.mix_skills if SKILLS[s].terrain() and s != task.skill]
    entity_mix = [(s, dd) for s, dd in task.mix_skills if not SKILLS[s].terrain() and s != task.skill
                  and s != "survive"]

    def width() -> int:
        return rng.randint(9, 12) + round(4 * n * rng.random())

    segments: list[_Segment] = []
    if skill.terrain():
        segments = [_Segment(skill.name, d, width()) for _ in range(1 + round(2 * ramp(d, 0.2, 0.9)))]
    elif skill.name != "survive":
        for _ in range(1 + round(2 * d)):
            if terrain_mix and rng.random() < max(m, 0.3):
                s, dd = rng.choice(terrain_mix)
                segments.append(_Segment(s, min(dd, 0.8 * d + 0.1), width()))
            else:
                segments.append(_Segment("flat", 0.0, width()))
    else:
        segments = [_Segment("flat", 0.0, 22 + round(10 * n))]
    # Mixing: other terrain skills join as extra segments.
    for _ in range(2):
        if terrain_mix and rng.random() < m * 0.75:
            s, dd = rng.choice(terrain_mix)
            segments.insert(rng.randint(0, len(segments)), _Segment(s, dd * (0.5 + 0.5 * rng.random()), width()))
    overlays = []
    if not skill.terrain():
        overlays.append((skill.name, d))
    for s, dd in entity_mix:
        if rng.random() < m:
            overlays.append((s, dd * (0.4 + 0.6 * rng.random())))
    return segments, overlays


def _library_segment(task: LevelTask, rng: random.Random) -> Level | None:
    if task.library <= 0 or rng.random() >= task.library:
        return None
    from noita_rl.levels.library import load_library

    return load_library(task.library_path or None).pick(task.skill, task.difficulty, rng)


# ----- building -------------------------------------------------------------------------------


def _compose(task: LevelTask, rng: random.Random, catalog: Catalog) -> Level:
    from noita_rl.levels.skills import flat

    segments, overlays = _plan(task, rng)
    library_room = _library_segment(task, rng)
    if library_room is not None:
        if library_room.meta.get("segment", True) and len(segments) > 1:
            index = rng.randrange(len(segments))
            segments[index] = _Segment("library", task.difficulty, library_room.cols - 2, library_room)
        else:
            return _decorate_library(library_room, task, overlays, rng, catalog)
    connectors = [rng.randint(1, 2 + round(2 * task.natural)) for _ in segments]
    used = 1 + LEAD + sum(s.width for s in segments) + sum(connectors) + 2 + GOAL_W + 1
    cols = min(MAX_COLS, max(MIN_COLS, used))
    spare = cols - used
    while spare > 0:  # pad short levels with walking room between the pieces
        connectors[rng.randrange(len(connectors))] += 1
        spare -= 1
    b = Builder(cols, rng, catalog, natural=task.natural)
    spans = []
    c = 1 + LEAD
    for segment, gap in zip(segments, connectors, strict=True):
        x0, x1 = c, min(c + segment.width - 1, cols - GOAL_W - 4)
        if x1 - x0 < 4:
            break
        b.carry(x0)
        if segment.room is not None:
            _stamp_room(b, x0, segment.room)
            x1 = x0 + segment.room.cols - 3
            b.notes.append(f"room:{segment.room.name}")
        elif segment.skill == "flat":
            flat(b, x0, x1, 0.0)
        else:
            motif = rng.choice(SKILLS[segment.skill].unlocked(segment.difficulty))
            motif(b, x0, x1, segment.difficulty)
        spans.append((x0, x1))
        if x1 + 1 < cols:
            b.carry(x1 + 1)  # the connector and what follows continue at the exit height
        c = x1 + 1 + gap
    b.carry(min(c, cols - 1))

    survive = task.skill == "survive"
    for name, dd in overlays:
        skill = SKILLS[name]
        total = {"collect": 1 + round(3 * dd), "evade": 1 + round(2 * dd), "combat": 1 + round(3 * dd),
                 "survive": 1 + round(3 * dd)}[name]
        targets = spans or [(1 + LEAD, cols - GOAL_W - 3)]
        for i in range(total):
            x0, x1 = targets[i % len(targets)]
            skill.overlay(b, x0, x1, dd, 1)  # type: ignore[call-arg]
        if skill.adds_need:
            b.needs.add(skill.adds_need)
    level = _carve(b, task, survive)
    _naturalize(level, b, task.natural, rng)
    _settle(level, catalog)
    if rng.random() < 0.5:
        level = _mirror(level)
    level.meta.update(skills=sorted({task.skill, *(s.skill for s in segments if s.skill not in ("flat", "library")),
                                     *(n for n, _ in overlays)}),
                      focus=task.skill, difficulty=task.difficulty, mix=task.mix, natural=task.natural,
                      seed=task.seed, built=b.notes)
    return level


def _settle(level: Level, catalog: Catalog) -> None:
    """Put every entity where it can be once the terrain is final: gold in the nearest air
    cell at or above where it was placed; enemies on the ground below that. An entity with
    no such place, or an enemy whose ground is a hazard, is dropped."""
    kept = []
    for e in level.entities:
        c, r = level.cell_of(e.x, e.y)
        while r > 0 and level.get(c, r) != "air":
            r -= 1
        if r <= 0:
            continue
        if e.role == "enemy":
            while level.get(c, r + 1) == "air":
                r += 1
            below = level.get(c, r + 1)
            if below is None or catalog.is_hazard(below) or catalog.kind(below) == "liquid":
                continue
        e.x, e.y = level.center(c, r)
        kept.append(e)
    level.entities = kept


def _floor_below(room: Level, col: int, row: int) -> int:
    """The lowest air row at or below `row` in `col` before something to stand on."""
    while room.get(col, row + 1) == "air":
        row += 1
    return row


def _stamp_room(b: Builder, x0: int, room: Level) -> None:
    """A hand-built room's inside (its border walls dropped) as the columns from x0."""
    sc, sr = room.cell_of(room.spawn[0], room.spawn[1] - 1)
    entry = _floor_below(room, sc, sr)
    shift = b.floor[x0 - 1] - entry
    inner = room.cols - 2
    for c in range(inner):
        b.floor[x0 + c] = shift + room.rows - 3
        b.ceil[x0 + c] = None
    for r in range(1, room.rows):
        for c in range(1, room.cols - 1):
            b.paint(x0 + c - 1, r + shift, x0 + c - 1, r + shift, room.get(c, r) or "air")
    if room.goal:
        gc, gr = room.cell_of((room.goal[0] + room.goal[2]) / 2, room.goal[3] - 1)
        exit_row = _floor_below(room, gc, gr) + shift
    else:
        exit_row = b.floor[x0 - 1]
    b.floor[x0 + inner - 1] = exit_row
    for e in room.entities:
        ec, er = room.cell_of(e.x, e.y - 1)
        b.entities.append((x0 + ec - 1, er + shift, e.role, e.path, e.gold))
    for need in room.needs():
        if need in ("collect_gold", "kill_all"):
            b.needs.add(need)
    b.protect.update(range(x0, x0 + inner))


def _carve(b: Builder, task: LevelTask, survive: bool) -> Level:
    cols = b.cols
    floors = b.floor[1:cols - 1]
    lo, hi = min(floors), max(floors)
    tops = [c for c in b.ceil if c is not None]
    top_air = min(lo - 6, hi - 16, *(t for t in tops)) if tops else min(lo - 6, hi - 16)
    for x0, y0, _, _, _ in b.paints:
        top_air = min(top_air, y0)
    offset = top_air - 1
    rows = hi - offset + 3
    solid = b.solid()
    level = Level(level_name(task), cols, rows, 8, palette=["air", solid])
    level.tiles = [1] * (cols * rows)
    for c in range(1, cols - 1):
        top = (b.ceil[c] - offset) if b.ceil[c] is not None else 1
        level.fill(c, max(1, top), c, b.floor[c] - offset, "air")
    for x0, y0, x1, y1, material in b.paints:
        level.fill(x0, y0 - offset, x1, y1 - offset, material)
    for c, r, role, path, gold in b.entities:
        x, y = level.center(c, r - offset)
        level.entities.append(Entity(path, x, y, role, gold))
    level.spawn = level.center(SPAWN_COL, b.floor[SPAWN_COL] - offset)
    focus = SKILLS[task.skill]
    level.objective = focus.objective
    needs = set(b.needs)
    wants_goal = focus.objective == "reach_goal" or (focus.objective == "collect_gold" and task.difficulty >= 0.6
                                                     and len(b.notes) > 0)
    if wants_goal and not survive:
        gx1 = cols - 2
        gx0 = gx1 - GOAL_W + 1
        floor = b.floor[gx0] - offset
        level.goal_cells(gx0, floor - 3, gx1, floor)
        needs.add("reach_goal")
    level.require = sorted(n for n in needs if n != level.objective and n != "survive")
    level.meta["protect"] = sorted(b.protect)
    level.meta["floor"] = [f - offset for f in b.floor]
    return level


def _naturalize(level: Level, b: Builder, n: float, rng: random.Random) -> None:
    """Make an editor-like level look and play more like a cave, as `n` goes 0 -> 1:
    one-cell bumps on open floors, a ragged ceiling, side pockets, varied rock."""
    if n <= 0:
        level.meta.pop("protect", None)
        level.meta.pop("floor", None)
        return
    protect = set(level.meta.pop("protect", []))
    floor = level.meta.pop("floor")
    solid = b.solid()
    cols = level.cols
    zone = set(range(0, LEAD + 2)) | set(range(cols - GOAL_W - 3, cols))  # spawn and goal stay flat
    # Bumps: a single raised cell on flat ground (a hop), never next to another change.
    for c in range(2, cols - 2):
        if c in protect or c in zone or rng.random() >= 0.3 * n:
            continue
        if floor[c - 1] == floor[c] == floor[c + 1] and level.get(c, floor[c] - 1) == "air":
            level.set(c, floor[c], solid)
    # A ragged ceiling: hang rock from the top, keeping 7 rows of air over the floor nearby.
    hang = 0
    for c in range(1, cols - 1):
        hang = max(0, min(round(5 * n), hang + rng.choice([-1, 0, 1])))
        near = min(floor[max(1, c - 2):min(cols - 1, c + 3)])
        for r in range(1, min(1 + hang, near - 7) + 1):
            if level.get(c, r) == "air" and c not in protect:
                level.set(c, r, solid)
    # Side pockets: dead-end hollows in the rock around the corridor, to look into.
    for _ in range(round(3 * n * rng.random() + n)):
        c = rng.randint(LEAD + 2, cols - GOAL_W - 4)
        top = next((r for r in range(1, level.rows) if level.get(c, r) == "air"), None)
        if top is None or top < 4:
            continue
        cy = top - 2
        radius = 1.5 + rng.random() * 1.5
        for r in range(max(1, cy - 3), cy + 4):
            for x in range(max(1, c - 3), min(cols - 1, c + 4)):
                if math.hypot(x - c, r - cy) <= radius:
                    level.set(x, r, "air")
    # Varied rock: veins of dense rock, and from 0.7 sealed pockets of coal or soil.
    if n >= 0.5:
        _veins(level, solid, "rock_hard", round(4 * n), rng, sealed=False)
    if n >= 0.7:
        _veins(level, solid, rng.choice(["coal", "soil"]), round(3 * n), rng, sealed=True)


def _veins(level: Level, host: str, material: str, count: int, rng: random.Random, sealed: bool) -> None:
    for _ in range(count):
        c, r = rng.randrange(level.cols), rng.randrange(level.rows)
        cells = [(c + dc, r + dr) for dc in (-1, 0, 1) for dr in (-1, 0, 1) if rng.random() < 0.7]
        # Sealed: only where everything around is the host rock, so powders can't fall out.
        ring = {(x + dx, y + dy) for x, y in cells for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
        if not all(level.get(x, y) == host for x, y in (ring if sealed else cells)):
            continue
        for x, y in cells:
            level.set(x, y, material)


def _decorate_library(room: Level, task: LevelTask, overlays: list[tuple[str, float]], rng: random.Random,
                      catalog: Catalog) -> Level:
    """A hand-built room on its own, with the mix's gold and enemies added to its floor."""
    level = Level.from_dict(room.to_dict())
    level.name = level_name(task)
    floors = []
    for c in range(1, level.cols - 1):
        for r in range(level.rows - 2, 0, -1):
            if level.get(c, r) == "air" and level.get(c, r - 1) == "air" and level.get(c, r + 1) not in (None, "air"):
                floors.append((c, r))
                break
    sc, _ = level.cell_of(*level.spawn)
    floors = [(c, r) for c, r in floors if abs(c - sc) > 3]
    for name, dd in overlays:
        if not floors:
            break
        for _ in range(1 + round(2 * dd)):
            c, r = rng.choice(floors)
            x, y = level.center(c, r)
            if name == "collect":
                lift = rng.randint(0, round(1 + 5 * dd))
                level.entities.append(Entity(GOLD, x, y - 8 * lift if level.get(c, r - lift) == "air" else y,
                                             "gold", 50))
                if level.objective != "collect_gold" and "collect_gold" not in level.require:
                    level.require.append("collect_gold")
            elif name in ("evade", "combat"):
                level.entities.append(Entity(Builder(1, rng, catalog).pick_enemy(dd), x, y, "enemy"))
                if name == "combat" and level.objective != "kill_all" and "kill_all" not in level.require:
                    level.require.append("kill_all")
    if rng.random() < 0.5 and room.meta.get("mirror", True):
        level = _mirror(level)
    level.meta.update(skills=sorted({task.skill, *(n for n, _ in overlays)}), focus=task.skill,
                      difficulty=task.difficulty, mix=task.mix, natural=task.natural, seed=task.seed,
                      built=[f"room:{room.name}"], source="library")
    return level


def _mirror(level: Level) -> Level:
    out = Level.from_dict(level.to_dict())
    cols, w = out.cols, out.width
    out.tiles = [level.tiles[r * cols + cols - 1 - c] for r in range(out.rows) for c in range(cols)]
    out.spawn = (w - level.spawn[0], level.spawn[1])
    if level.goal:
        x0, y0, x1, y1 = level.goal
        out.goal = (w - x1, y0, w - x0, y1)
    for e in out.entities:
        e.x = w - e.x
    out.meta["mirrored"] = True
    return out


def _seconds(level: Level, task: LevelTask, goal_steps: int | None) -> float:
    d = task.difficulty
    enemies, gold = level.counts()
    if level.objective == "survive":
        seconds = 10 + 20 * d
    elif level.objective == "kill_all":
        seconds = 15 + 8 * enemies
    else:
        seconds = 15 + 0.4 * (goal_steps or level.cols) * (2 - d)
        if "collect_gold" in level.needs():
            seconds += 6 * (gold // 50) + 0.2 * level.cols * (2 - d)
    return float(min(120, 5 * math.ceil(seconds / 5)))


def _layout(level: Level) -> tuple:
    return tuple(level.palette[t] for t in level.tiles)


@lru_cache(maxsize=1)
def _benchmark_layouts() -> frozenset:
    try:
        from noita_rl.benchmark import SUITES
        from noita_rl.levels.level import from_room
    except ImportError:  # pragma: no cover
        return frozenset()
    layouts = set()
    for build in SUITES.values():
        try:
            for bench in build():
                if getattr(bench, "room", None) is not None:
                    layouts.add(_layout(from_room(bench.room)))
        except Exception:  # world suites have no rooms
            continue
    return frozenset(layouts)


def describe(level: Level) -> str:
    meta = level.meta
    return (f"{level.name}: {level.cols}x{level.rows}, {level.objective}"
            f"{' + ' + ','.join(level.require) if level.require else ''}, {level.seconds:g} s, "
            f"skills {','.join(meta.get('skills', []))}, built {' '.join(meta.get('built', []))}")


def library_root() -> Path:
    return Path(__file__).resolve().parents[3] / "rooms"
