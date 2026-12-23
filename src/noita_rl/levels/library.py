import tomllib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from noita_rl.levels.level import Level, editor_rooms
from noita_rl.levels.skills import SKILLS

if TYPE_CHECKING:
    import random

ROOMS = Path(__file__).resolve().parents[3] / "game" / "rooms"
MANIFEST = ROOMS / "library.toml"
DEFAULT_DIFFICULTY = 0.5
DEFAULT_TOLERANCE = 0.15


@dataclass
class Entry:
    name: str
    skills: list[str]
    difficulty: float
    segment: bool = True
    mirror: bool = True
    level: Level | None = None


@dataclass
class Library:
    entries: list[Entry] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    def pick(
        self,
        skill: str,
        difficulty: float,
        rng: "random.Random",
        tolerance: float = DEFAULT_TOLERANCE,
    ) -> Level | None:
        near = [
            e
            for e in self.entries
            if e.level is not None
            and skill in e.skills
            and abs(e.difficulty - difficulty) <= tolerance
        ]
        if not near:
            return None
        entry = rng.choice(near)
        level = Level.from_dict(entry.level.to_dict())
        level.meta.update(segment=entry.segment, mirror=entry.mirror, library=entry.name)
        return level

    def skills(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for e in self.entries:
            for s in e.skills:
                counts[s] = counts.get(s, 0) + 1
        return counts


def find_room(name: str, root: Path = ROOMS) -> Level | None:
    for path in (root / "levels" / f"{name}.json", root / f"room-{name}.json"):
        if path.is_file():
            for level in editor_rooms(path):
                return level
    editor = root / "editor"
    paths = sorted(editor.glob("*.json")) if editor.is_dir() else []
    for path in paths:
        for level in editor_rooms(path):
            if level.name == name:
                return level
    return None


@lru_cache(maxsize=4)
def load_library(path: str | None = None) -> Library:
    manifest = Path(path) if path else MANIFEST
    if not manifest.is_file():
        return Library()
    data = tomllib.loads(manifest.read_text(encoding="utf-8"))
    root = manifest.parent
    library = Library()
    for item in data.get("room", []):
        unknown = [s for s in item.get("skills", []) if s not in SKILLS]
        if unknown:
            msg = f"{manifest}: room {item.get('name')!r} has unknown skills {unknown}"
            raise ValueError(msg)
        entry = Entry(
            item["name"],
            list(item.get("skills", [])),
            float(item.get("difficulty", DEFAULT_DIFFICULTY)),
            bool(item.get("segment", True)),
            bool(item.get("mirror", True)),
        )
        entry.level = find_room(entry.name, root)
        if entry.level is None:
            library.missing.append(entry.name)
        else:
            library.entries.append(entry)
    return library
