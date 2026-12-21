"""Skills: what a level teaches, and the pieces (motifs) levels are built from.

A level is a corridor from the spawn (left) to the goal (right), built column by column by
a Builder: every column has a floor (the lowest air row, where feet rest) and optionally a
ceiling (the top air row). A motif shapes the columns it is given: raises the floor into a
wall or a ledge, sinks it into a pit, fills a pit with lava, lowers the ceiling into a tunnel,
or places gold and enemies. Skills are lists of motifs that unlock with difficulty (0..1):

    jump     steps, low walls, dips, low tunnels                       reach the goal
    fly      tall walls, ledges up, climbs (levitation)                reach the goal
    hazard   lava/acid pits to clear, hazard floors with stepping stones reach the goal
    descend  drops, platforms down (hazards below at high difficulty)  reach the goal
    collect  gold at growing heights and distances                     collect all gold
    evade    enemies on the way (they hurt; there is no need to fight)  reach the goal
    survive  an arena with enemies until the time runs out             survive
    combat   enemies to kill (needs an action set with fire and aim)   kill all enemies

Terrain skills (jump, fly, hazard, descend) build segments; entity skills (collect, evade,
combat) also overlay their entities onto other skills' segments, which is how a level
combines what several skills taught. The composer (compose.py) decides which.

Numbers here are design choices, not measurements; the reachability check (reach.py) and
training outcomes say how hard a level really is.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field

from noita_rl.levels.catalog import Catalog

GOLD = "data/entities/items/pickup/goldnugget_50.xml"
GOLD_VALUE = 50
# Mines enemies by how they fight, for when the catalog has no spawn tables.
FALLBACK_ENEMIES = {
    "melee": ["data/entities/animals/zombie_weak.xml"],
    "ranged": ["data/entities/animals/slimeshooter_weak.xml", "data/entities/animals/shotgunner_weak.xml"],
}
RANGED_HINTS = ("shooter", "shotgunner", "mage", "sniper", "giant")


def ramp(d: float, start: float = 0.0, end: float = 1.0) -> float:
    """0 below start, rising linearly to 1 at end."""
    return min(1.0, max(0.0, (d - start) / (end - start)))


@dataclass
class Builder:
    """A level under construction, in provisional rows (shifted to fit when finished)."""

    cols: int
    rng: random.Random
    catalog: Catalog
    natural: float = 0.0
    base: int = 40  # provisional floor row of the spawn
    floor: list[int] = field(default_factory=list)
    ceil: list[int | None] = field(default_factory=list)  # None: open to the top
    paints: list[tuple[int, int, int, int, str]] = field(default_factory=list)  # x0, y0, x1, y1, material
    entities: list[tuple[int, int, str, str, int | None]] = field(default_factory=list)  # col, row, role, path, gold
    needs: set[str] = field(default_factory=set)
    protect: set[int] = field(default_factory=set)  # columns whose shape a motif relies on
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.floor = self.floor or [self.base] * self.cols
        self.ceil = self.ceil or [None] * self.cols

    # ----- shaping --------------------------------------------------------------------------

    def carry(self, start: int) -> None:
        """Columns from `start` on continue at the floor of column start - 1."""
        for c in range(start, self.cols):
            self.floor[c] = self.floor[start - 1]
            self.ceil[c] = None

    def paint(self, x0: int, y0: int, x1: int, y1: int, material: str) -> None:
        self.paints.append((x0, y0, x1, y1, material))

    def solid(self) -> str:
        """What walls, floors and obstacles are made of: steel in editor-like levels, rock
        once they start to look natural."""
        return "steel_static" if self.natural < 0.25 else "rock_static"

    def hazard_material(self, d: float) -> str:
        options = ["lava"] + (["acid"] if d >= 0.5 else []) + (["radioactive_liquid"] if d >= 0.8 else [])
        return self.rng.choice(options)

    # ----- entities -------------------------------------------------------------------------

    def gold(self, col: int, row: int) -> None:
        self.entities.append((col, row, "gold", GOLD, GOLD_VALUE))

    def enemy(self, col: int, row: int, path: str) -> None:
        self.entities.append((col, row, "enemy", path, None))

    def pick_enemy(self, d: float, ranged: bool | None = None) -> str:
        """An enemy from the Mines spawn table (weighted as the game weights it). Low
        difficulty prefers melee; ranged ones come in with difficulty."""
        table = [e for e in self.catalog.spawn_table("coalmine") if e["entity"] and e["max"] > 0]
        if not table:
            pool = FALLBACK_ENEMIES["ranged" if (ranged if ranged is not None else self.rng.random() < d) else "melee"]
            return self.rng.choice(pool)
        if ranged is None:
            ranged = self.rng.random() < ramp(d, 0.2, 0.9)
        pool = [e for e in table if any(h in e["entity"] for h in RANGED_HINTS) == ranged] or table
        weights = [e["prob"] for e in pool]
        return self.rng.choices(pool, weights=weights)[0]["entity"]


Motif = Callable[[Builder, int, int, float], None]


# ----- terrain motifs (columns x0..x1 inclusive; floor at entry = b.floor[x0 - 1]) ------------


def step(b: Builder, x0: int, x1: int, d: float) -> None:
    """A step up (1-3 cells), and maybe back down."""
    h = min(3, 1 + round(2 * ramp(d, 0.0, 0.6)) + b.rng.choice([-1, 0, 0]))
    h = max(1, h)
    a = b.rng.randint(x0 + 1, max(x0 + 1, x0 + (x1 - x0) // 3))
    for c in range(a, x1 + 1):
        b.floor[c] = b.floor[x0 - 1] - h
    if x1 - a > 5 and b.rng.random() < 0.5:
        down = b.rng.randint(a + 3, x1 - 1)
        for c in range(down, x1 + 1):
            b.floor[c] = b.floor[x0 - 1]
    b.protect.update(range(x0, x1 + 1))
    b.notes.append(f"step{h}")


def low_wall(b: Builder, x0: int, x1: int, d: float) -> None:
    """A wall to jump: 1 cell at d = 0, up to 4 (a jump and a little levitation)."""
    _wall(b, x0, x1, max(1, min(4, 1 + round(3 * d) + b.rng.choice([-1, 0, 0]))), b.rng.randint(1, 2))


def tall_wall(b: Builder, x0: int, x1: int, d: float) -> None:
    """A wall to levitate over: 4 cells at d = 0, up to 10."""
    _wall(b, x0, x1, max(4, min(10, 4 + round(6 * d) + b.rng.randint(-1, 1))), b.rng.randint(1, 3))


def _wall(b: Builder, x0: int, x1: int, h: int, width: int) -> None:
    base = b.floor[x0 - 1]
    x = b.rng.randint(x0 + 1, max(x0 + 1, x1 - width - 1))
    for c in range(x, min(x1, x + width - 1) + 1):
        b.floor[c] = base - h
    b.protect.update(range(x - 1, x + width + 1))
    b.notes.append(f"wall{h}")


def dip(b: Builder, x0: int, x1: int, d: float) -> None:
    """A pit with a floor (no hazard): 2-3 deep, 2 to 6 wide."""
    depth = b.rng.randint(2, 3)
    width = max(2, min(x1 - x0 - 1, 2 + round(4 * d) + b.rng.randint(-1, 0)))
    x = b.rng.randint(x0 + 1, max(x0 + 1, x1 - width))
    for c in range(x, x + width):
        b.floor[c] = b.floor[x0 - 1] + depth
    b.protect.update(range(x - 1, x + width + 1))
    b.notes.append(f"dip{width}")


def tunnel(b: Builder, x0: int, x1: int, d: float) -> None:
    """A low passage, 3 cells high, 4 to 12 long."""
    length = max(4, min(x1 - x0 + 1, 4 + round(8 * d) + b.rng.randint(0, 2)))
    x = b.rng.randint(x0, max(x0, x1 - length + 1))
    for c in range(x, x + length):
        b.ceil[c] = b.floor[c] - 2
    b.protect.update(range(x, x + length))
    b.notes.append(f"tunnel{length}")


def ledge_up(b: Builder, x0: int, x1: int, d: float) -> None:
    """The way on is higher: a cliff 3 cells up at d = 0, up to 9."""
    h = max(3, min(9, 3 + round(6 * d) + b.rng.randint(-1, 1)))
    x = b.rng.randint(x0 + 2, max(x0 + 2, x0 + (x1 - x0) // 2))
    for c in range(x, x1 + 1):
        b.floor[c] = b.floor[x0 - 1] - h
    b.protect.update(range(x - 2, x + 2))
    b.notes.append(f"ledge{h}")


def climb(b: Builder, x0: int, x1: int, d: float) -> None:
    """A staircase of ledges, each 3-6 up, with short landings: up to about 15 cells."""
    level = b.floor[x0 - 1]
    x = x0 + 1
    steps = 2 + round(2 * d)
    for _ in range(steps):
        if x + 3 > x1:
            break
        h = b.rng.randint(3, 3 + round(3 * d))
        level -= h
        for c in range(x, x1 + 1):
            b.floor[c] = level
        b.protect.update(range(x - 1, x + 2))
        x += b.rng.randint(3, 4)
    b.notes.append(f"climb{b.floor[x0 - 1] - level}")


def drop(b: Builder, x0: int, x1: int, d: float) -> None:
    """The way on is lower: a drop of 3 cells at d = 0, up to 12."""
    h = max(3, min(12, 3 + round(9 * d) + b.rng.randint(-1, 1)))
    x = b.rng.randint(x0 + 1, max(x0 + 1, x0 + (x1 - x0) // 2))
    for c in range(x, x1 + 1):
        b.floor[c] = b.floor[x0 - 1] + h
    b.protect.update(range(x - 1, x + 2))
    b.notes.append(f"drop{h}")


def platforms_down(b: Builder, x0: int, x1: int, d: float) -> None:
    """Several drops onto narrow platforms; from d = 0.6 a hazard pool waits below them."""
    level = b.floor[x0 - 1]
    x = x0 + 1
    hazard = b.hazard_material(d) if d >= 0.6 else None
    while x + 4 <= x1:
        h = b.rng.randint(3, 3 + round(4 * d))
        width = b.rng.randint(2, 4)
        level += h
        for c in range(x, min(x1, x + width - 1) + 1):
            b.floor[c] = level
        if hazard and x + width + 2 <= x1:
            # a pool just past the platform: miss the next one and land in it
            for c in range(x + width, min(x1, x + width + 1) + 1):
                b.floor[c] = level + 2
            b.paint(x + width, level + 1, min(x1, x + width + 1), level + 2, hazard)
        b.protect.update(range(x - 1, x + width + 2))
        x += width + (2 if hazard else 0)
    for c in range(x, x1 + 1):
        b.floor[c] = level
    b.notes.append(f"platforms_down{level - b.floor[x0 - 1]}")


def hazard_pit(b: Builder, x0: int, x1: int, d: float) -> None:
    """A pool of lava (acid, sludge from d = 0.5) flush with the floor: 2 cells wide at
    d = 0, up to 8."""
    width = max(2, min(x1 - x0 - 1, 2 + round(6 * d) + b.rng.randint(-1, 0)))
    depth = 2
    x = b.rng.randint(x0 + 1, max(x0 + 1, x1 - width))
    base = b.floor[x0 - 1]
    material = b.hazard_material(d)
    for c in range(x, x + width):
        b.floor[c] = base + depth
    b.paint(x, base + 1, x + width - 1, base + depth, material)
    b.protect.update(range(x - 1, x + width + 1))
    b.notes.append(f"{material}_pit{width}")


def stepping_stones(b: Builder, x0: int, x1: int, d: float) -> None:
    """A long hazard floor with one-cell pillars to hop between (gaps grow with d)."""
    base = b.floor[x0 - 1]
    material = b.hazard_material(d)
    gap = 2 + round(2 * d)
    a, z = x0 + 1, x1 - 1
    for c in range(a, z + 1):
        b.floor[c] = base + 2
    b.paint(a, base + 1, z, base + 2, material)
    for c in range(a + gap, z, gap + 1):
        b.paint(c, base + 1, c, base + 2, b.solid())
        b.floor[c] = base
    b.protect.update(range(x0, x1 + 1))
    b.notes.append(f"{material}_stones{gap}")


# ----- entity motifs (also used as overlays on other skills' segments) ------------------------


def place_gold(b: Builder, x0: int, x1: int, d: float, count: int | None = None) -> None:
    """Gold on the way: at feet height at d = 0, up to 8 cells up (levitation) at d = 1."""
    count = count if count is not None else 1 + round(2 * d)
    for _ in range(count):
        c = b.rng.randint(x0, x1)
        top = b.ceil[c] if b.ceil[c] is not None else b.floor[c] - 12
        lift = b.rng.randint(0, round(1 + 7 * d))
        row = max(top + 1, b.floor[c] - lift)
        b.gold(c, row)
    b.needs.add("collect_gold")


def place_enemies(b: Builder, x0: int, x1: int, d: float, count: int | None = None) -> None:
    """Enemies standing on the floor of the segment (Mines enemies, ranged from about 0.3)."""
    count = count if count is not None else 1 + round(2 * d)
    for _ in range(count):
        c = b.rng.randint(x0, x1)
        b.enemy(c, b.floor[c], b.pick_enemy(d))


def flat(b: Builder, x0: int, x1: int, d: float) -> None:
    """Nothing: walk on."""


@dataclass(frozen=True)
class Skill:
    name: str
    objective: str  # the primary objective of a level focused on this skill
    motifs: tuple[tuple[Motif, float], ...]  # (motif, difficulty it unlocks at)
    overlay: Motif | None = None  # entities this skill adds to other skills' segments
    adds_need: str | None = None  # the requirement its overlay brings (collect_gold, kill_all)
    vertical: bool = False  # its segments change height a lot (taller levels)
    actions: tuple[str, ...] = ()  # buttons the agent needs beyond movement
    description: str = ""

    def terrain(self) -> bool:
        return self.overlay is None

    def unlocked(self, d: float) -> list[Motif]:
        return [m for m, at in self.motifs if d >= at] or [self.motifs[0][0]]


SKILLS: dict[str, Skill] = {s.name: s for s in [
    Skill("jump", "reach_goal", ((step, 0.0), (low_wall, 0.0), (dip, 0.2), (tunnel, 0.3)),
          description="steps, low walls, dips and low tunnels"),
    Skill("fly", "reach_goal", ((tall_wall, 0.0), (ledge_up, 0.0), (climb, 0.5)), vertical=True,
          description="levitation: tall walls, ledges up, climbs"),
    Skill("hazard", "reach_goal", ((hazard_pit, 0.0), (stepping_stones, 0.5)),
          description="lava, acid and sludge to clear"),
    Skill("descend", "reach_goal", ((drop, 0.0), (platforms_down, 0.4)), vertical=True,
          description="drops and platforms down"),
    Skill("collect", "collect_gold", ((flat, 0.0),), overlay=place_gold, adds_need="collect_gold",
          description="gold to pick up, higher and further with difficulty"),
    Skill("evade", "reach_goal", ((flat, 0.0),), overlay=place_enemies,
          description="enemies on the way; no need to fight them"),
    Skill("survive", "survive", ((flat, 0.0),), overlay=place_enemies,
          description="an arena with enemies until the time runs out"),
    Skill("combat", "kill_all", ((flat, 0.0),), overlay=place_enemies, adds_need="kill_all",
          actions=("fire",), description="enemies to kill (needs fire and aim actions)"),
]}
TERRAIN = [name for name, s in SKILLS.items() if s.terrain()]
CODES = {"jump": "jp", "fly": "fl", "hazard": "hz", "descend": "ds", "collect": "co", "evade": "ev",
         "survive": "sv", "combat": "cb", "library": "lb", "mixed": "mx"}

