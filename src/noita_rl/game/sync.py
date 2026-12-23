import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

    from noita_rl.game.modsettings import Value

SYNC_REQUEST_KEY = "noita_rl.editor_sync_request"


def room_paths(settings: dict[str, "Value"]) -> "Iterator[tuple[Path, str]]":
    editor_paths = {"noita_rl.editor_draft": Path("editor/draft.json")}
    editor_paths.update(
        {f"noita_rl.editor_slot_{slot}": Path(f"editor/slot-{slot}.json") for slot in range(1, 4)}
    )
    for key, blueprint in sorted(settings.items()):
        if not isinstance(blueprint, str) or not blueprint.startswith(("NRE1:", "NRE2:", "NRE3:")):
            continue
        name = re.fullmatch(r"noita_rl\.room_([a-z][a-z0-9_]{0,23})", key)
        if name:
            yield Path(f"room-{name[1]}.json"), blueprint
        elif key in editor_paths:
            yield editor_paths[key], blueprint


def sync_rooms(settings: dict[str, "Value"], output: Path) -> "Iterator[Path]":
    for relative, blueprint in room_paths(settings):
        path = output / relative
        if write_export(path, {"rooms": [blueprint]}):
            yield path


def course_room_ids(settings: dict[str, "Value"], slot: int) -> list[str]:
    return [
        room_id
        for room_id in str(settings.get(f"noita_rl.course_slot_{slot}") or "").split(",")
        if room_id
    ]


def course_blueprints(settings: dict[str, "Value"], ids: list[str]) -> list[str]:
    rooms = []
    for room_id in ids:
        blueprint = settings.get(f"noita_rl.room_{room_id}")
        if not isinstance(blueprint, str):
            msg = f"Room {room_id} is missing: open it in the editor and click Save for courses"
            raise TypeError(msg)
        rooms.append(blueprint)
    return rooms


def sync_courses(settings: dict[str, "Value"], output: Path) -> "Iterator[Path]":
    problems = []
    for slot in range(1, 10):
        ids = course_room_ids(settings, slot)
        if not ids:
            continue
        try:
            blueprints = course_blueprints(settings, ids)
        except ValueError as error:
            problems.append(f"Course slot {slot}: {error}")
            continue
        path = output / f"slot-{slot}.json"
        if write_export(path, {"room_order": ids, "rooms": blueprints}):
            yield path
    if problems:
        raise ValueError("\n".join(problems))


def write_export(path: Path, data: dict[str, list[str]]) -> bool:
    content = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    if path.is_file() and path.read_bytes() == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
            pending = Path(temporary.name)
            temporary.write(content)
        pending.replace(path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
    return True
