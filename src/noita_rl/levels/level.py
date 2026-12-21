"""Levels: rooms with no fixed palette, size, entity list or time limit.

The editor's NRE2 blueprint (provision.Room) has 8 materials, 3 entity kinds, a 32 x 20 grid
and 5 time limits, because it stores one digit per cell. A Level names everything instead:
any Noita material, any entity file, any size, a primary objective plus requirements, a
loadout, and free-form metadata (which skills it teaches, how hard it is, where it came
from).

Two encodings:

* JSON (`to_json` / `from_json`): the saved, human-readable form. Terrain is ASCII art with
  a per-level legend, so a diff shows what changed:

      {"format": "noita_rl.level/1", "name": "jump_02", "cell": 8,
       "legend": {".": "air", "=": "steel_static", "^": "lava"},
       "rows": ["====...", "=....=", ...],
       "spawn": [28, 135], "goal": [216, 112, 248, 144],
       "objective": "reach_goal", "require": ["collect_gold"], "seconds": 30,
       "entities": [{"role": "gold", "x": 120, "y": 60,
                     "path": "data/entities/items/pickup/goldnugget_50.xml", "gold": 50}],
       "loadout": {"hp": 4, "wands": [{"entity": "data/entities/items/wand_level_01.xml",
                                      "spells": ["LIGHT_BULLET"]}]},
       "meta": {"skills": ["jump"], "difficulty": 0.3}}

* NRL1 (`encode`): one line the mod reads (mod/files/level/level.lua documents it).

Positions are world pixels from the level's top-left corner; spawn is the player's feet.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from noita_rl.provision import HEIGHT as ROOM_ROWS
from noita_rl.provision import TIME_LIMITS, Room
from noita_rl.provision import WIDTH as ROOM_COLS

FORMAT = "noita_rl.level/1"
OBJECTIVES = ("reach_goal", "kill_all", "collect_gold", "survive")  # EditorModel order
ROLES = ("enemy", "gold", "item", "prop")
# The editor's palette (EditorModel.materials) and entities (EditorModel.entities), 1-based.
EDITOR_MATERIALS = ("air", "rock_static", "wood_static", "steel_static", "water", "lava", "snow_static", "gold_static")
EDITOR_ENTITIES = {
    1: ("data/entities/animals/slimeshooter_weak.xml", "enemy", None),
    2: ("data/entities/animals/zombie.xml", "enemy", None),
    3: ("data/entities/items/pickup/goldnugget_50.xml", "gold", 50),
}
DEFAULT_WAND = "data/entities/items/wand_level_01.xml"
NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
TOKEN = re.compile(r"^[^\s;]+$")  # NRL1 fields: no spaces, no record separators
# Legend characters, in the order a new material gets one (the first few are conventional).
LEGEND_CHARS = "&+@:;?<>/|-_ABCDFIJKLMNOQRSUVWXYZabdefhijklmnopqrtuvxyz0123456789"
CONVENTIONAL = {"air": ".", "steel_static": "=", "rock_static": "#", "rock_hard": "H", "water": "~",
                "lava": "^", "acid": "!", "radioactive_liquid": "%", "coal": "c", "soil": "s",
                "wood_static": "w", "gold_static": "g", "snow_static": "*", "templebrick_static": "T"}


@dataclass
class Entity:
    path: str
    x: float
    y: float
    role: str = "prop"  # enemy (counts for kill_all), gold (counts for collect_gold), item, prop
    gold: int | None = None  # gold it is worth (role gold)

    def to_dict(self) -> dict[str, Any]:
        out = {"role": self.role, "x": self.x, "y": self.y, "path": self.path}
        if self.gold is not None:
            out["gold"] = self.gold
        return out


@dataclass
class Wand:
    entity: str = DEFAULT_WAND
    spells: list[str] = field(default_factory=lambda: ["LIGHT_BULLET"])
    # capacity, reload, delay (frames), charge, mana, shuffle (0/1), spread (degrees),
    # per_round: set on the loaded wand, replacing its own (random) ones. Empty: keep them.
    stats: dict[str, float] = field(default_factory=dict)

    def record(self) -> str:
        text = f"wand {self.entity}"
        if self.spells or self.stats:
            text += " " + (",".join(self.spells) or "-")
        if self.stats:
            text += " " + ",".join(f"{k}={_num(v)}" for k, v in self.stats.items())
        return text


@dataclass
class Level:
    name: str
    cols: int
    rows: int
    cell: int = 8
    palette: list[str] = field(default_factory=lambda: ["air"])
    tiles: list[int] = field(default_factory=list)  # 0-based palette indices, row by row
    spawn: tuple[float, float] = (28.0, 132.0)
    goal: tuple[float, float, float, float] | None = None  # x0, y0, x1, y1 pixels, inclusive
    objective: str = "reach_goal"
    require: list[str] = field(default_factory=list)
    seconds: float = 30.0
    hp: float = 4.0
    wands: list[Wand] = field(default_factory=lambda: [Wand()])
    potions: list[str] = field(default_factory=list)  # flasks to start with, by material
    entities: list[Entity] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.tiles:
            self.tiles = [self.palette.index("air") if "air" in self.palette else 0] * (self.cols * self.rows)

    # ----- cells ----------------------------------------------------------------------------

    @property
    def width(self) -> int:
        return self.cols * self.cell

    @property
    def height(self) -> int:
        return self.rows * self.cell

    @property
    def frames(self) -> int:
        return max(1, round(self.seconds * 60))

    def index(self, material: str) -> int:
        if material not in self.palette:
            self.palette.append(material)
        return self.palette.index(material)

    def get(self, col: int, row: int) -> str | None:
        if 0 <= col < self.cols and 0 <= row < self.rows:
            return self.palette[self.tiles[row * self.cols + col]]
        return None

    def set(self, col: int, row: int, material: str) -> Level:
        if 0 <= col < self.cols and 0 <= row < self.rows:
            self.tiles[row * self.cols + col] = self.index(material)
        return self

    def fill(self, x0: int, y0: int, x1: int, y1: int, material: str) -> Level:
        """Cells x0..x1, y0..y1 inclusive (clipped to the level)."""
        index = self.index(material)
        for row in range(max(0, y0), min(self.rows - 1, y1) + 1):
            for col in range(max(0, x0), min(self.cols - 1, x1) + 1):
                self.tiles[row * self.cols + col] = index
        return self

    def cell_of(self, x: float, y: float) -> tuple[int, int]:
        """The cell containing pixel (x, y)."""
        return int(x // self.cell), int(y // self.cell)

    def center(self, col: int, row: int) -> tuple[float, float]:
        return col * self.cell + self.cell / 2, row * self.cell + self.cell / 2

    def feet(self, col: int, row: int) -> tuple[float, float]:
        """Where a player or enemy standing in cell (col, row) has its feet (the cell's
        bottom, a pixel up, so the position is inside the cell)."""
        return col * self.cell + self.cell / 2, (row + 1) * self.cell - 1

    def goal_cells(self, x0: int, y0: int, x1: int, y1: int) -> Level:
        self.goal = (x0 * self.cell, y0 * self.cell, (x1 + 1) * self.cell, (y1 + 1) * self.cell)
        return self

    def compact(self) -> Level:
        """Drop unused palette entries (keeps air first if present)."""
        used = sorted(set(self.tiles), key=lambda i: (self.palette[i] != "air", i))
        remap = {old: new for new, old in enumerate(used)}
        self.palette = [self.palette[i] for i in used]
        self.tiles = [remap[i] for i in self.tiles]
        return self

    # ----- task -----------------------------------------------------------------------------

    def needs(self) -> list[str]:
        return [self.objective] + [r for r in self.require if r != self.objective]

    def counts(self) -> tuple[int, int]:
        enemies = sum(1 for e in self.entities if e.role == "enemy")
        gold = sum(e.gold or 0 for e in self.entities if e.role == "gold")
        return enemies, gold

    def in_goal(self, x: float, y: float) -> bool:
        if self.goal is None:
            return False
        x0, y0, x1, y1 = self.goal
        return x0 <= x <= x1 and y0 <= y <= y1

    def problem(self) -> str | None:
        """None if the mod can play and score this level (NoitaLevel.problem), else why."""
        if not NAME.match(self.name):
            return f"name {self.name!r}: lowercase letters, digits and _, starting with a letter"
        if self.cols < 1 or self.rows < 1 or self.cols * self.rows > 512 * 512 or len(self.tiles) != self.cols * self.rows:
            return "bad size"
        if self.cell not in (4, 8, 10):
            return "cell must be 4, 8 or 10 pixels (the mod has strips for those)"
        if self.objective not in OBJECTIVES or any(r not in OBJECTIVES[:3] for r in self.require):
            return "bad objective or requirement (survive can't be a requirement)"
        for token in [*self.palette, *(e.path for e in self.entities),
                      *(w.entity for w in self.wands), *(s for w in self.wands for s in w.spells), *self.potions]:
            if not TOKEN.match(token):
                return f"{token!r} contains a space or ';'"
        if any(e.role not in ROLES for e in self.entities):
            return "entity role must be one of " + ", ".join(ROLES)
        col, row = self.cell_of(self.spawn[0], self.spawn[1] - 1)
        if self.get(col, row) != "air" or self.get(col, row - 1) != "air":
            return "Player spawn needs air in its cell and the cell above."
        enemies, gold = self.counts()
        for need in self.needs():
            if need == "reach_goal":
                if self.goal is None:
                    return "Reach goal needs a goal zone."
                if self.in_goal(*self.spawn):
                    return "Player spawn is inside the goal zone."
            elif need == "kill_all" and enemies == 0:
                return "Kill all enemies needs at least one enemy."
            elif need == "collect_gold" and gold == 0:
                return "Collect all gold needs at least one gold pickup."
        if self.seconds <= 0 or self.hp <= 0:
            return "time limit and hp must be positive"
        return None

    # ----- NRL1 (for the mod) ---------------------------------------------------------------

    def encode(self) -> str:
        issue = self.problem()
        if issue:
            raise ValueError(f"Level {self.name} can't be played: {issue}")
        runs, previous, count = [], None, 0
        for tile in self.tiles:
            if tile == previous:
                count += 1
                continue
            if previous is not None:
                runs.append(f"{count}:{previous + 1}" if count > 1 else str(previous + 1))
            previous, count = tile, 1
        runs.append(f"{count}:{previous + 1}" if count > 1 else str(previous + 1))
        records = [
            "NRL1", f"name {self.name}", f"size {self.cols} {self.rows} {self.cell}",
            "mat " + " ".join(self.palette), "tiles " + ",".join(runs),
            f"spawn {_num(self.spawn[0])} {_num(self.spawn[1])}",
        ]
        if self.goal is not None:
            records.append("goal " + " ".join(_num(v) for v in self.goal))
        records.append(f"obj {self.objective}")
        if self.require:
            records.append("req " + " ".join(self.require))
        records += [f"frames {self.frames}", f"hp {_num(self.hp)}"]
        records += [w.record() for w in self.wands]
        records += [f"potion {material}" for material in self.potions]
        for e in self.entities:
            records.append(f"ent {e.role} {_num(e.x)} {_num(e.y)} {e.path}" + (f" {e.gold}" if e.gold is not None else ""))
        return ";".join(records)

    # ----- JSON (saved) ---------------------------------------------------------------------

    def legend(self) -> dict[str, str]:
        chars, taken = {}, set()
        for material in self.palette:
            char = CONVENTIONAL.get(material)
            if char is None or char in taken:
                char = next(c for c in LEGEND_CHARS if c not in taken)
            chars[material] = char
            taken.add(char)
        return chars

    def to_dict(self) -> dict[str, Any]:
        legend = self.legend()
        rows = ["".join(legend[self.palette[self.tiles[r * self.cols + c]]] for c in range(self.cols))
                for r in range(self.rows)]
        return {
            "format": FORMAT, "name": self.name, "cell": self.cell,
            "legend": {char: material for material, char in legend.items()}, "rows": rows,
            "spawn": list(self.spawn), "goal": list(self.goal) if self.goal else None,
            "objective": self.objective, "require": list(self.require), "seconds": self.seconds,
            "entities": [e.to_dict() for e in self.entities],
            "loadout": {"hp": self.hp, "potions": list(self.potions),
                        "wands": [{"entity": w.entity, "spells": list(w.spells), **({"stats": w.stats} if w.stats else {})}
                                  for w in self.wands]},
            "meta": self.meta,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=1)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Level:
        if data.get("format") != FORMAT:
            raise ValueError(f"Not a {FORMAT} level (format {data.get('format')!r})")
        legend, rows = data["legend"], data["rows"]
        palette = list(dict.fromkeys(legend.values()))
        index = {char: palette.index(material) for char, material in legend.items()}
        if not rows or any(len(r) != len(rows[0]) for r in rows):
            raise ValueError("rows must all have the same length")
        tiles = [index[c] for row in rows for c in row]
        loadout = data.get("loadout", {})
        return cls(
            name=data["name"], cols=len(rows[0]), rows=len(rows), cell=int(data.get("cell", 8)),
            palette=palette, tiles=tiles, spawn=tuple(data["spawn"]),
            goal=tuple(data["goal"]) if data.get("goal") else None,
            objective=data.get("objective", "reach_goal"), require=list(data.get("require", [])),
            seconds=float(data.get("seconds", 30)), hp=float(loadout.get("hp", 4)),
            wands=[Wand(w["entity"], list(w.get("spells", [])), dict(w.get("stats", {})))
                   for w in loadout.get("wands", [])] or [Wand()],
            potions=list(loadout.get("potions", [])),
            entities=[Entity(e["path"], e["x"], e["y"], e.get("role", "prop"), e.get("gold")) for e in data.get("entities", [])],
            meta=dict(data.get("meta", {})),
        )

    @classmethod
    def from_json(cls, text: str) -> Level:
        return cls.from_dict(json.loads(text))

    def save(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json() + "\n", encoding="utf-8")
        return path

    # ----- looking at it --------------------------------------------------------------------

    def render(self) -> list[str]:
        """ASCII art with P (spawn), G (goal), E (enemy), $ (gold), o (other entity)."""
        legend = self.legend()
        grid = [[legend[self.palette[self.tiles[r * self.cols + c]]] for c in range(self.cols)] for r in range(self.rows)]
        if self.goal:
            for r in range(self.rows):
                for c in range(self.cols):
                    if self.in_goal(*self.center(c, r)) and grid[r][c] == legend.get("air", "."):
                        grid[r][c] = "G"
        for e in self.entities:
            c, r = self.cell_of(e.x, e.y - 1)
            if 0 <= c < self.cols and 0 <= r < self.rows:
                grid[r][c] = {"enemy": "E", "gold": "$"}.get(e.role, "o")
        c, r = self.cell_of(self.spawn[0], self.spawn[1] - 1)
        if 0 <= c < self.cols and 0 <= r < self.rows:
            grid[r][c] = "P"
        return ["".join(row) for row in grid]


def _num(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.2f}".rstrip("0")


# ----- the editor's blueprints ------------------------------------------------------------------


def decode_blueprint(text: str) -> Room:
    """An NRE1/NRE2 string (EditorModel.encode) as a provision.Room."""
    match = re.fullmatch(r"NRE2:(\d+):([1-8]+):([0-3]+):([\d,\-]+):(\d):(\d):([a-z][a-z0-9_]*)", text)
    old = re.fullmatch(r"NRE1:(\d+):([1-8]+):([0-3]+)", text)
    if not match and not old:
        raise ValueError("not an NRE1/NRE2 blueprint")
    spawn, tiles, objects = (match or old).group(1, 2, 3)
    if len(tiles) != ROOM_COLS * ROOM_ROWS or len(objects) != len(tiles):
        raise ValueError("blueprint has the wrong number of cells")
    room = Room(match[7] if match else "room")
    room.tiles = [int(t) for t in tiles]
    room.objects = {i + 1: int(o) for i, o in enumerate(objects) if o != "0"}
    index = int(spawn) - 1
    room.spawn = (index % ROOM_COLS, index // ROOM_COLS)
    if match:
        goal = match[4]
        room.goal = None if goal == "-" else tuple(int(v) for v in goal.split(","))
        room.objective = OBJECTIVES[int(match[5]) - 1]
        room.seconds = TIME_LIMITS[int(match[6]) - 1]
    return room


def from_room(room: Room | str, name: str | None = None) -> Level:
    """The same room as a Level: identical terrain, spawn, goal, entities and task."""
    if isinstance(room, str):
        room = decode_blueprint(room)
    level = Level(name or room.name, ROOM_COLS, ROOM_ROWS, 8, palette=list(EDITOR_MATERIALS),
                  tiles=[t - 1 for t in room.tiles], objective=room.objective, seconds=room.seconds)
    sx, sy = room.spawn
    level.spawn = (sx * 8 + 4, sy * 8 + 4)  # EditorModel.position: the cell's centre
    if room.goal:
        level.goal_cells(*room.goal)
    for index, kind in sorted(room.objects.items()):
        col, row = (index - 1) % ROOM_COLS, (index - 1) // ROOM_COLS
        path, role, gold = EDITOR_ENTITIES[kind]
        level.entities.append(Entity(path, col * 8 + 4, row * 8 + 4, role, gold))
    level.meta["source"] = "editor"
    return level.compact()


def load_level(source: str | Path | dict | Level | Room) -> Level:
    """A Level from a Level, Room, NRE2/NRL1 string, JSON text, dict or JSON/room file."""
    if isinstance(source, Level):
        return source
    if isinstance(source, Room):
        return from_room(source)
    if isinstance(source, dict):
        return Level.from_dict(source)
    if isinstance(source, Path) or (isinstance(source, str) and source.endswith(".json") and Path(source).is_file()):
        levels = list(editor_rooms(Path(source)))
        if len(levels) != 1:
            raise ValueError(f"{source} holds {len(levels)} rooms; load it with editor_rooms()")
        return levels[0]
    text = str(source).strip()
    if text.startswith(("NRE1:", "NRE2:")):
        return from_room(text)
    if text.startswith("{"):
        return Level.from_json(text)
    raise ValueError("Give a Level, a provision.Room, an NRE2 blueprint, level JSON or a .json file")


def editor_rooms(path: Path) -> Iterable[Level]:
    """Levels from a sync-rooms file: rooms/room-<name>.json or rooms/editor/slot-<n>.json
    (a JSON object with "rooms": [NRE2, ...]) or a level JSON."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict) and data.get("format") == FORMAT:
        yield Level.from_dict(data)
        return
    blueprints = data.get("rooms", []) if isinstance(data, dict) else []
    if isinstance(data, dict) and isinstance(data.get("blueprint"), str):
        blueprints = [data["blueprint"]]
    for text in blueprints:
        yield from_room(text)
