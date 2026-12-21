"""Hand-built rooms the curriculum can use, listed in rooms/library.toml:

    [[room]]
    name = "lesson_01"     # which room (see below for where it is looked up)
    skills = ["jump"]      # the skills it teaches (names from skills.SKILLS)
    difficulty = 0.2       # where it sits on those skills' 0..1 scale
    segment = true         # may be one piece of a composed level (spawn left, goal right)
    mirror = true          # may be flipped left to right

A room is looked up, in order, as rooms/levels/<name>.json (a level file),
rooms/room-<name>.json (written by `noita-rl sync-rooms`), then any rooms/editor/*.json
blueprint with that name. With a library, a task for a skill sometimes (the task's
`library` probability) plays a library room tagged with that skill within `tolerance` of the
task's difficulty: alone, with the task's mix of gold and enemies added, or as one segment
of a composed level.
"""

from __future__ import annotations

import random
import tomllib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from noita_rl.levels.level import Level, editor_rooms

ROOMS = Path(__file__).resolve().parents[3] / "rooms"
MANIFEST = ROOMS / "library.toml"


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

    def pick(self, skill: str, difficulty: float, rng: random.Random, tolerance: float = 0.15) -> Level | None:
        near = [e for e in self.entries if e.level is not None and skill in e.skills
                and abs(e.difficulty - difficulty) <= tolerance]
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
    for path in sorted((root / "editor").glob("*.json")) if (root / "editor").is_dir() else []:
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
    from noita_rl.levels.skills import SKILLS

    for item in data.get("room", []):
        unknown = [s for s in item.get("skills", []) if s not in SKILLS]
        if unknown:
            raise ValueError(f"{manifest}: room {item.get('name')!r} has unknown skills {unknown}")
        entry = Entry(item["name"], list(item.get("skills", [])), float(item.get("difficulty", 0.5)),
                      bool(item.get("segment", True)), bool(item.get("mirror", True)))
        entry.level = find_room(entry.name, root)
        if entry.level is None:
            library.missing.append(entry.name)
        else:
            library.entries.append(entry)
    return library
