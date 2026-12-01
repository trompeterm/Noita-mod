"""Shared courses: courses saved in the editor, written to the repository so everyone can
train on the same ones.

    courses/<name>.json   one file per course, committed to git. It embeds every room's
                          blueprint (the editor's NRE2 save string), so it doesn't depend on
                          anyone's local Noita settings, plus a text preview for code review.

`noita-rl courses export` writes these files from your Noita settings. `noita-rl install-mod`
bundles all of them into the installed mod (files/shared_courses.lua), where they show up
under Mod settings > Course to play and in the editor's course slots.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

FORMAT = 1
WIDTH, HEIGHT = 32, 20
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
SHARED_LUA = Path("files") / "shared_courses.lua"  # inside the mod folder

# Preview characters (EditorModel.materials / entities order). Spaces are air.
MATERIAL_CHARS = " #w=~Ls$"  # air, rock, wood, steel, water, lava, snow, gold
OBJECT_CHARS = {1: "S", 2: "Z", 3: "g"}  # slime shooter, zombie, gold pickup
OBJECTIVES = {1: "reach_goal", 2: "kill_all", 3: "collect_gold", 4: "survive"}
TIME_LIMITS = {1: 10, 2: 20, 3: 30, 4: 60, 5: 120}

_NRE2 = re.compile(r"^NRE2:(\d+):([1-8]+):([0-3]+):([\d,\-]+):(\d):(\d):([a-z][a-z0-9_]*)$")


@dataclass(frozen=True)
class Blueprint:
    """A decoded room (same rules as EditorModel.decode in mod/files/editor/model.lua)."""

    name: str
    spawn: int  # 1-based cell index
    tiles: str  # WIDTH * HEIGHT digits, material index 1..8
    objects: str  # WIDTH * HEIGHT digits, 0 = none
    goal: tuple[int, int, int, int] | None  # x0, y0, x1, y1 in cells, inclusive
    objective: int
    time: int

    @classmethod
    def decode(cls, text: str) -> Blueprint:
        match = _NRE2.match(text or "")
        if not match:
            raise ValueError("not an NRE2 room blueprint")
        spawn, tiles, objects, goal, objective, time, name = match.groups()
        spawn, objective, time = int(spawn), int(objective), int(time)
        if len(tiles) != WIDTH * HEIGHT or len(objects) != len(tiles):
            raise ValueError("wrong grid size")
        if not 1 <= spawn <= WIDTH * HEIGHT or objective not in OBJECTIVES or time not in TIME_LIMITS:
            raise ValueError("invalid spawn, objective or time limit")
        if len(name) > 32:
            raise ValueError("name too long")
        rect = None
        if goal != "-":
            parts = goal.split(",")
            if len(parts) != 4 or not all(p.isdigit() for p in parts):
                raise ValueError("invalid goal")
            x0, y0, x1, y1 = map(int, parts)
            if x1 < x0 or y1 < y0 or x1 >= WIDTH or y1 >= HEIGHT:
                raise ValueError("invalid goal")
            rect = (x0, y0, x1, y1)
        return cls(name, spawn, tiles, objects, rect, objective, time)

    def preview(self) -> list[str]:
        """The room as text: one string per row. P player, S/Z enemies, g gold, G goal (on air)."""
        rows = []
        for y in range(HEIGHT):
            row = []
            for x in range(WIDTH):
                i = y * WIDTH + x
                char = MATERIAL_CHARS[int(self.tiles[i]) - 1]
                if i + 1 == self.spawn:
                    char = "P"
                elif self.objects[i] != "0":
                    char = OBJECT_CHARS[int(self.objects[i])]
                elif char == " " and self.goal and self.goal[0] <= x <= self.goal[2] and self.goal[1] <= y <= self.goal[3]:
                    char = "G"
                row.append(char)
            rows.append("".join(row))
        return rows


def valid_name(name: str) -> bool:
    return bool(NAME_RE.match(name or ""))


def course_document(name: str, room_ids: list[str], blueprints: dict[str, str], description: str = "") -> dict:
    """Build (and validate) the JSON document for one course."""
    if not valid_name(name):
        raise ValueError(f"Course name {name!r}: use a-z, 0-9 and _, starting with a letter (max 32)")
    if not room_ids:
        raise ValueError("The course has no rooms")
    rooms = {}
    for room_id in dict.fromkeys(room_ids):
        text = blueprints.get(room_id)
        if text is None:
            raise ValueError(f"Room {room_id!r} is in the course but has no saved blueprint "
                             "(load it in the editor and click Save for courses)")
        try:
            room = Blueprint.decode(text)
        except ValueError as error:
            raise ValueError(f"Room {room_id!r}: {error}") from None
        rooms[room_id] = {
            "objective": OBJECTIVES[room.objective], "time_limit_s": TIME_LIMITS[room.time],
            "blueprint": text, "preview": room.preview(),
        }
    return {"format": FORMAT, "name": name, "description": description, "rooms": list(room_ids),
            "room_blueprints": rooms}


def load_course(path: Path) -> dict:
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if document.get("format") != FORMAT:
        raise ValueError(f"{path}: unsupported course format {document.get('format')!r}")
    if Path(path).stem != document.get("name"):
        raise ValueError(f"{path}: file name must match the course name {document.get('name')!r}")
    blueprints = {room_id: room["blueprint"] for room_id, room in document.get("room_blueprints", {}).items()}
    # Re-validate everything, so a hand-edited or badly merged file fails here, not in Noita.
    return course_document(document["name"], document.get("rooms", []), blueprints, document.get("description", ""))


def load_courses(directory: Path) -> list[dict]:
    directory = Path(directory)
    if not directory.is_dir():
        return []
    return [load_course(path) for path in sorted(directory.glob("*.json"))]


def write_course(directory: Path, document: dict) -> Path:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{document['name']}.json"
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return path


def _lua_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "") + '"'


def render_lua(courses: list[dict]) -> str:
    """The mod's view of the shared courses (loaded by editor.lua and settings.lua)."""
    lines = ["-- Generated by `noita-rl install-mod` from the repository's courses/*.json. Don't edit.",
             "NOITA_RL_SHARED_COURSES = {"]
    for course in courses:
        rooms = ", ".join(_lua_string(r) for r in course["rooms"])
        blueprints = ", ".join(f"[{_lua_string(room_id)}] = {_lua_string(room['blueprint'])}"
                               for room_id, room in course["room_blueprints"].items())
        lines.append(f"    {{name = {_lua_string(course['name'])}, description = {_lua_string(course['description'])},")
        lines.append(f"     rooms = {{{rooms}}},")
        lines.append(f"     blueprints = {{{blueprints}}}}},")
    lines.append("}")
    return "\n".join(lines) + "\n"


def local_courses(settings: dict) -> dict[int, list[str]]:
    """Saved course slots in a mod_settings.bin: {slot: [room ids]}."""
    slots = {}
    for key, value in settings.items():
        match = re.fullmatch(r"noita_rl\.course_slot_(\d+)", key)
        if match and isinstance(value, str) and value:
            slots[int(match.group(1))] = [room for room in value.split(",") if room]
    return dict(sorted(slots.items()))


def local_blueprints(settings: dict) -> dict[str, str]:
    prefix = "noita_rl.room_"
    return {key[len(prefix):]: value for key, value in settings.items()
            if key.startswith(prefix) and isinstance(value, str)}
