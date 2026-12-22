import json
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

from noita_rl.cli.paths import under_output
from noita_rl.game.modsettings import (
    default_mod_settings_path,
    read_mod_settings,
)
from noita_rl.game.sync import (
    SYNC_REQUEST_KEY,
    course_blueprints,
    course_room_ids,
    sync_courses,
    sync_rooms,
)
from noita_rl.settings import Settings

_MOD_SETTING_VALUE_MAX = 120


def mod_settings_path(path: Path | None) -> Path:
    return path if path is not None else default_mod_settings_path()


def settings_show() -> int:
    settings = Settings()
    for key, value in settings.model_dump().items():
        print(f"{key} = {value!r}")
    return 0


def settings_install(
    source: Path | None = None,
    dest: Path | None = None,
    *,
    force: bool = False,
) -> int:
    cfg = Settings()
    src = source if source is not None else cfg.mod_source
    dst = dest if dest is not None else cfg.mod_install
    if not force and noita_is_running():
        print("Noita is running. Close it first: the game only loads mod files at startup.")
        print("Use --force to skip this check.")
        return 1
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    print(f"Installed {src} -> {dst}")
    return 0


def mod_settings_show(path: Path | None = None) -> int:
    bin_path = mod_settings_path(path)
    try:
        settings = read_mod_settings(bin_path)
    except (OSError, ValueError) as error:
        print(f"Could not read {bin_path}: {error}")
        return 1
    print(f"{bin_path}")
    for name, value in sorted(settings.items()):
        if not name.startswith("noita_rl."):
            continue
        shown = (
            value
            if not isinstance(value, str) or len(value) <= _MOD_SETTING_VALUE_MAX
            else f"<{len(value)} chars>"
        )
        print(f"  {name} = {shown}")
    stage = settings.get("noita_rl.debug_stage")
    if stage is None:
        print("No editor breadcrumbs yet: the mod has not run since it was installed.")
    else:
        print(f"Last stage reached: {stage}")
    return 0


def mod_settings_export(slot: int = 1, out: Path | None = None, path: Path | None = None) -> int:
    bin_path = mod_settings_path(path)
    settings = read_mod_settings(bin_path)
    ids = course_room_ids(settings, slot)
    if not ids:
        print(f"Course slot {slot} is empty in {bin_path}")
        return 1
    try:
        rooms = course_blueprints(settings, ids)
    except ValueError as error:
        print(error)
        return 1
    text = json.dumps({"rooms": rooms}, indent=2) + "\n"
    if out:
        target = under_output(out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(f"Wrote {len(rooms)} rooms ({', '.join(ids)}) to {target}")
    else:
        print(text, end="")
    return 0


def _sync_once(
    source: Path,
    output: Path,
    course_output: Path,
    *,
    on_request: bool,
    last_request: object,
) -> tuple[object, bool]:
    settings = read_mod_settings(source)
    request = settings.get(SYNC_REQUEST_KEY)
    if on_request and (request is None or request == last_request):
        return last_request, False
    for saved in sync_rooms(settings, output):
        print(f"Saved {saved}", flush=True)
    for saved in sync_courses(settings, course_output):
        print(f"Saved {saved}", flush=True)
    if on_request:
        print(f"Synced rooms to {output} and courses to {course_output}", flush=True)
    return request, True


def mod_settings_sync(
    out: Path | None = None,
    courses_out: Path | None = None,
    path: Path | None = None,
    *,
    watch: bool = False,
    on_request: bool = False,
) -> int:
    if watch and on_request:
        msg = "Use at most one of --watch and --on-request"
        raise ValueError(msg)
    source = mod_settings_path(path)
    output = out if out is not None else Path("game/rooms")
    course_output = courses_out if courses_out is not None else output.parent / "courses"
    previous_error = None
    last_request = None
    continuous = watch or on_request
    if continuous:
        event = "in-game sync requests" if on_request else "room saves"
        print(f"Watching {source} for {event}. Press Ctrl+C to stop.", flush=True)
    try:
        while True:
            try:
                last_request, _changed = _sync_once(
                    source,
                    output,
                    course_output,
                    on_request=on_request,
                    last_request=last_request,
                )
            except (OSError, ValueError, IndexError, struct.error) as error:
                message = f"Could not sync all rooms and courses from {source}: {error}"
                if message != previous_error:
                    print(message, file=sys.stderr, flush=True)
                previous_error = message
                if not continuous:
                    return 1
            else:
                previous_error = None
                if not continuous:
                    return 0
            time.sleep(1)
    except KeyboardInterrupt:
        return 0


def noita_is_running() -> bool:
    if sys.platform != "win32":
        return False
    try:
        tasklist = shutil.which("tasklist") or "tasklist"
        out = subprocess.run(  # noqa: S603
            [tasklist, "/FI", "IMAGENAME eq noita.exe", "/NH"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "noita.exe" in out.lower()
