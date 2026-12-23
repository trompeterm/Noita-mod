from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import random

    from noita_rl.levels.catalog import Catalog

GOLD = "data/entities/items/pickup/goldnugget_50.xml"
GOLD_VALUE = 50
FALLBACK_ENEMIES = {
    "melee": ["data/entities/animals/zombie_weak.xml"],
    "ranged": [
        "data/entities/animals/slimeshooter_weak.xml",
        "data/entities/animals/shotgunner_weak.xml",
    ],
}
RANGED_HINTS = ("shooter", "shotgunner", "mage", "sniper", "giant")
STEEL_BELOW = 0.25
ACID_FROM = 0.5
RADIOACTIVE_FROM = 0.8
STEP_LONG = 5
HALF = 0.5
PLATFORM_HAZARD_FROM = 0.6


def ramp(d: float, start: float = 0.0, end: float = 1.0) -> float:
    return min(1.0, max(0.0, (d - start) / (end - start)))


@dataclass
class Builder:
    cols: int
    rng: "random.Random"
    catalog: "Catalog"
    natural: float = 0.0
    base: int = 40
    floor: list[int] = field(default_factory=list)
    ceil: list[int | None] = field(default_factory=list)
    paints: list[tuple[int, int, int, int, str]] = field(default_factory=list)
    entities: list[tuple[int, int, str, str, int | None]] = field(default_factory=list)
    needs: set[str] = field(default_factory=set)
    protect: set[int] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.floor = self.floor or [self.base] * self.cols
        self.ceil = self.ceil or [None] * self.cols

    def carry(self, start: int) -> None:
        for c in range(start, self.cols):
            self.floor[c] = self.floor[start - 1]
            self.ceil[c] = None

    def paint(self, x0: int, y0: int, x1: int, y1: int, material: str) -> None:
        self.paints.append((x0, y0, x1, y1, material))

    def solid(self) -> str:
        return "steel_static" if self.natural < STEEL_BELOW else "rock_static"

    def hazard_material(self, d: float) -> str:
        options = ["lava"]
        if d >= ACID_FROM:
            options.append("acid")
        if d >= RADIOACTIVE_FROM:
            options.append("radioactive_liquid")
        return self.rng.choice(options)

    def gold(self, col: int, row: int) -> None:
        self.entities.append((col, row, "gold", GOLD, GOLD_VALUE))

    def enemy(self, col: int, row: int, path: str) -> None:
        self.entities.append((col, row, "enemy", path, None))

    def pick_enemy(self, d: float, *, ranged: bool | None = None) -> str:
        table = [e for e in self.catalog.spawn_table("coalmine") if e["entity"] and e["max"] > 0]
        if not table:
            use_ranged = ranged if ranged is not None else self.rng.random() < d
            pool = FALLBACK_ENEMIES["ranged" if use_ranged else "melee"]
            return self.rng.choice(pool)
        if ranged is None:
            ranged = self.rng.random() < ramp(d, 0.2, 0.9)
        pool = [e for e in table if any(h in e["entity"] for h in RANGED_HINTS) == ranged] or table
        weights = [e["prob"] for e in pool]
        return self.rng.choices(pool, weights=weights)[0]["entity"]


Motif = Callable[[Builder, int, int, float], None]


def step(b: Builder, x0: int, x1: int, d: float) -> None:
    h = min(3, 1 + round(2 * ramp(d, 0.0, 0.6)) + b.rng.choice([-1, 0, 0]))
    h = max(1, h)
    a = b.rng.randint(x0 + 1, max(x0 + 1, x0 + (x1 - x0) // 3))
    for c in range(a, x1 + 1):
        b.floor[c] = b.floor[x0 - 1] - h
    if x1 - a > STEP_LONG and b.rng.random() < HALF:
        down = b.rng.randint(a + 3, x1 - 1)
        for c in range(down, x1 + 1):
            b.floor[c] = b.floor[x0 - 1]
    b.protect.update(range(x0, x1 + 1))
    b.notes.append(f"step{h}")


def low_wall(b: Builder, x0: int, x1: int, d: float) -> None:
    _wall(
        b, x0, x1, max(1, min(4, 1 + round(3 * d) + b.rng.choice([-1, 0, 0]))), b.rng.randint(1, 2)
    )


def tall_wall(b: Builder, x0: int, x1: int, d: float) -> None:
    _wall(b, x0, x1, max(4, min(10, 4 + round(6 * d) + b.rng.randint(-1, 1))), b.rng.randint(1, 3))


def _wall(b: Builder, x0: int, x1: int, h: int, width: int) -> None:
    base = b.floor[x0 - 1]
    x = b.rng.randint(x0 + 1, max(x0 + 1, x1 - width - 1))
    for c in range(x, min(x1, x + width - 1) + 1):
        b.floor[c] = base - h
    b.protect.update(range(x - 1, x + width + 1))
    b.notes.append(f"wall{h}")


def dip(b: Builder, x0: int, x1: int, d: float) -> None:
    depth = b.rng.randint(2, 3)
    width = max(2, min(x1 - x0 - 1, 2 + round(4 * d) + b.rng.randint(-1, 0)))
    x = b.rng.randint(x0 + 1, max(x0 + 1, x1 - width))
    for c in range(x, x + width):
        b.floor[c] = b.floor[x0 - 1] + depth
    b.protect.update(range(x - 1, x + width + 1))
    b.notes.append(f"dip{width}")


def tunnel(b: Builder, x0: int, x1: int, d: float) -> None:
    length = max(4, min(x1 - x0 + 1, 4 + round(8 * d) + b.rng.randint(0, 2)))
    x = b.rng.randint(x0, max(x0, x1 - length + 1))
    for c in range(x, x + length):
        b.ceil[c] = b.floor[c] - 2
    b.protect.update(range(x, x + length))
    b.notes.append(f"tunnel{length}")


def ledge_up(b: Builder, x0: int, x1: int, d: float) -> None:
    h = max(3, min(9, 3 + round(6 * d) + b.rng.randint(-1, 1)))
    x = b.rng.randint(x0 + 2, max(x0 + 2, x0 + (x1 - x0) // 2))
    for c in range(x, x1 + 1):
        b.floor[c] = b.floor[x0 - 1] - h
    b.protect.update(range(x - 2, x + 2))
    b.notes.append(f"ledge{h}")


def climb(b: Builder, x0: int, x1: int, d: float) -> None:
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
    h = max(3, min(12, 3 + round(9 * d) + b.rng.randint(-1, 1)))
    x = b.rng.randint(x0 + 1, max(x0 + 1, x0 + (x1 - x0) // 2))
    for c in range(x, x1 + 1):
        b.floor[c] = b.floor[x0 - 1] + h
    b.protect.update(range(x - 1, x + 2))
    b.notes.append(f"drop{h}")


def platforms_down(b: Builder, x0: int, x1: int, d: float) -> None:
    level = b.floor[x0 - 1]
    x = x0 + 1
    hazard = b.hazard_material(d) if d >= PLATFORM_HAZARD_FROM else None
    while x + 4 <= x1:
        h = b.rng.randint(3, 3 + round(4 * d))
        width = b.rng.randint(2, 4)
        level += h
        for c in range(x, min(x1, x + width - 1) + 1):
            b.floor[c] = level
        if hazard and x + width + 2 <= x1:
            for c in range(x + width, min(x1, x + width + 1) + 1):
                b.floor[c] = level + 2
            b.paint(x + width, level + 1, min(x1, x + width + 1), level + 2, hazard)
        b.protect.update(range(x - 1, x + width + 2))
        x += width + (2 if hazard else 0)
    for c in range(x, x1 + 1):
        b.floor[c] = level
    b.notes.append(f"platforms_down{level - b.floor[x0 - 1]}")


def hazard_pit(b: Builder, x0: int, x1: int, d: float) -> None:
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
    base = b.floor[x0 - 1]
    material = b.hazard_material(d)
    gap = 2 + round(2 * d)
    a, z = (x0 + 1, x1 - 1)
    for c in range(a, z + 1):
        b.floor[c] = base + 2
    b.paint(a, base + 1, z, base + 2, material)
    for c in range(a + gap, z, gap + 1):
        b.paint(c, base + 1, c, base + 2, b.solid())
        b.floor[c] = base
    b.protect.update(range(x0, x1 + 1))
    b.notes.append(f"{material}_stones{gap}")


def place_gold(b: Builder, x0: int, x1: int, d: float, count: int | None = None) -> None:
    count = count if count is not None else 1 + round(2 * d)
    for _ in range(count):
        c = b.rng.randint(x0, x1)
        top = b.ceil[c] if b.ceil[c] is not None else b.floor[c] - 12
        lift = b.rng.randint(0, round(1 + 7 * d))
        row = max(top + 1, b.floor[c] - lift)
        b.gold(c, row)
    b.needs.add("collect_gold")


def place_enemies(b: Builder, x0: int, x1: int, d: float, count: int | None = None) -> None:
    count = count if count is not None else 1 + round(2 * d)
    for _ in range(count):
        c = b.rng.randint(x0, x1)
        b.enemy(c, b.floor[c], b.pick_enemy(d))


def flat(b: Builder, x0: int, x1: int, d: float) -> None:
    pass


@dataclass(frozen=True)
class Skill:
    name: str
    objective: str
    motifs: tuple[tuple[Motif, float], ...]
    overlay: Motif | None = None
    adds_need: str | None = None
    vertical: bool = False
    actions: tuple[str, ...] = ()
    description: str = ""

    def terrain(self) -> bool:
        return self.overlay is None

    def unlocked(self, d: float) -> list[Motif]:
        return [m for m, at in self.motifs if d >= at] or [self.motifs[0][0]]


SKILLS: dict[str, Skill] = {
    s.name: s
    for s in [
        Skill(
            "jump",
            "reach_goal",
            ((step, 0.0), (low_wall, 0.0), (dip, 0.2), (tunnel, 0.3)),
            description="steps, low walls, dips and low tunnels",
        ),
        Skill(
            "fly",
            "reach_goal",
            ((tall_wall, 0.0), (ledge_up, 0.0), (climb, 0.5)),
            vertical=True,
            description="levitation: tall walls, ledges up, climbs",
        ),
        Skill(
            "hazard",
            "reach_goal",
            ((hazard_pit, 0.0), (stepping_stones, 0.5)),
            description="lava, acid and sludge to clear",
        ),
        Skill(
            "descend",
            "reach_goal",
            ((drop, 0.0), (platforms_down, 0.4)),
            vertical=True,
            description="drops and platforms down",
        ),
        Skill(
            "collect",
            "collect_gold",
            ((flat, 0.0),),
            overlay=place_gold,
            adds_need="collect_gold",
            description="gold to pick up, higher and further with difficulty",
        ),
        Skill(
            "evade",
            "reach_goal",
            ((flat, 0.0),),
            overlay=place_enemies,
            description="enemies on the way; no need to fight them",
        ),
        Skill(
            "survive",
            "survive",
            ((flat, 0.0),),
            overlay=place_enemies,
            description="an arena with enemies until the time runs out",
        ),
        Skill(
            "combat",
            "kill_all",
            ((flat, 0.0),),
            overlay=place_enemies,
            adds_need="kill_all",
            actions=("fire",),
            description="enemies to kill (needs fire and aim actions)",
        ),
    ]
}
TERRAIN = [name for name, s in SKILLS.items() if s.terrain()]
CODES = {
    "jump": "jp",
    "fly": "fl",
    "hazard": "hz",
    "descend": "ds",
    "collect": "co",
    "evade": "ev",
    "survive": "sv",
    "combat": "cb",
    "library": "lb",
    "mixed": "mx",
}
