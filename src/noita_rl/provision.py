"""Prepare a Noita user-data directory for an unattended RL-agent run.

A headless instance (Linux/Wine on a cluster) has nobody to click through the menus, so
everything a person would set in game is written to files before launch:

* save00/mod_config.xml   the noita_rl mod enabled
* save00/mod_settings.bin Mode = RL agent, the course to play, its rooms
* save_shared/config.xml  windowed, fixed resolution, no pause when unfocused

Run Noita with ``-always_store_userdata_in_workdir`` so it reads these from its working
directory, which gives each instance its own isolated copy.
Rooms use the editor's NRE2 format (mod/files/editor/model.lua).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from noita_rl.modsettings import Value, write_mod_settings

WIDTH, HEIGHT = 32, 20
AIR, STEEL = 1, 4
OBJECTIVES = {"reach_goal": 1, "kill_all": 2, "collect_gold": 3, "survive": 4}
TIME_LIMITS = (10, 20, 30, 60, 120)  # seconds, model.lua M.time_limits


@dataclass
class Room:
    """A blueprint, like EditorModel.new(): a steel box with an air interior."""

    name: str
    tiles: list[int] = field(default_factory=lambda: [
        STEEL if x in (0, WIDTH - 1) or y == 0 or y >= HEIGHT - 2 else AIR
        for y in range(HEIGHT) for x in range(WIDTH)
    ])
    objects: dict[int, int] = field(default_factory=dict)  # 1-based cell -> entity kind
    spawn: tuple[int, int] = (3, 16)  # cell x, y (as in EditorModel.new)
    goal: tuple[int, int, int, int] | None = (27, 14, 30, 17)  # x0, y0, x1, y1 inclusive
    objective: str = "reach_goal"
    seconds: int = 30

    def set(self, x: int, y: int, material: int) -> Room:
        self.tiles[y * WIDTH + x] = material
        return self

    def encode(self) -> str:
        spawn = self.spawn[1] * WIDTH + self.spawn[0] + 1
        tiles = "".join(str(t) for t in self.tiles)
        objects = "".join(str(self.objects.get(i + 1, 0)) for i in range(WIDTH * HEIGHT))
        goal = ",".join(map(str, self.goal)) if self.goal else "-"
        return (f"NRE2:{spawn}:{tiles}:{objects}:{goal}:{OBJECTIVES[self.objective]}"
                f":{TIME_LIMITS.index(self.seconds) + 1}:{self.name}")


def flat_room(name: str = "flat") -> Room:
    """Walk right to the goal: the editor's default room."""
    return Room(name)


def step_room(name: str = "step") -> Room:
    """A two-tile block to jump over (like the toy env's 'step')."""
    room = Room(name)
    for y in (16, 17):
        for x in (14, 15):
            room.set(x, y, STEEL)
    return room


MOD_CONFIG = """<Mods>
  <Mod enabled="1" name="noita_rl" settings_fold_open="0" workshop_item_id="0" >
  </Mod>
</Mods>
"""

# Only what we need; Noita fills in every other config.xml key with its defaults.
CONFIG = """<Config
  application_pause_when_unfocused="0"
  audio_master_volume="0"
  backbuffer_height="{h}"
  backbuffer_width="{w}"
  framerate="{framerate}"
  fullscreen="0"
  internal_size_h="{ih}"
  internal_size_w="{iw}"
  last_started_game_version_hash="{version}"
  mods_disclaimer_accepted="1"
  mods_sandbox_enabled="{sandbox}"
  rendering_cosmetic_particle_count_coeff="{particles}"
  rendering_low_quality="{low}"
  rendering_low_resolution="{low}"
  rendering_pixel_art_antialiasing="0"
  replay_recorder_enabled="0"
  window_h="{h}"
  window_w="{w}"
  vsync="0"
  >
</Config>
"""


BUILTIN_ROOMS = {"flat": flat_room, "step": step_room}


def room_blueprint(room: Room | str) -> tuple[str, str]:
    """(name, saved text) for a Room, a levels.Level, a saved NRE2 blueprint or NRL1 level
    string, or a built-in room name."""
    if isinstance(room, Room):
        return room.name, room.encode()
    from noita_rl.levels.level import Level  # levels import this module

    if isinstance(room, Level):
        return room.name, room.encode()
    if isinstance(room, str) and room.startswith("NRL1;"):  # a level (mod/files/level/level.lua)
        return room.split(";", 2)[1].removeprefix("name "), room
    if room in BUILTIN_ROOMS:
        built = BUILTIN_ROOMS[room]()
        return built.name, built.encode()
    if room.startswith(("NRE1:", "NRE2:")):
        name = room.rsplit(":", 1)[-1] if room.startswith("NRE2:") else "room"
        return name, room
    raise ValueError(f"Unknown room {room!r}: use {sorted(BUILTIN_ROOMS)} or an NRE2 blueprint")


def provision(userdata: Path, rooms: Sequence[Room | str], *, slot: int = 1, overlay: bool = False,
              width: int = 1280, height: int = 720, extra: dict[str, Value] | None = None,
              game_dir: Path | None = None, low_quality: bool = True,
              internal_size: tuple[int, int] | None = None, framerate: int = 60,
              sandbox: bool = True) -> None:
    """Write save00/ and save_shared/ under `userdata` for an RL-agent run of `rooms`.

    game_dir (default: userdata) holds _version_hash.txt; recording it as the last started
    version stops Noita from opening its release-notes popup. low_quality turns down
    rendering, which matters with software OpenGL; it doesn't change the simulation.
    internal_size (default: width x height) is Noita's render resolution; the window
    stays width x height, which keeps the menu layout (and scripted clicks) fixed.
    sandbox=False lets mods that request it use the unrestricted Lua API (files, ffi).
    """
    if not 1 <= slot <= 9:
        raise ValueError("slot must be 1..9")
    save00, shared = Path(userdata) / "save00", Path(userdata) / "save_shared"
    save00.mkdir(parents=True, exist_ok=True)
    shared.mkdir(parents=True, exist_ok=True)
    (save00 / "mod_config.xml").write_text(MOD_CONFIG, encoding="utf-8")
    config = shared / "config.xml"
    if not config.exists():
        hash_file = Path(game_dir or userdata) / "_version_hash.txt"
        version = hash_file.read_text(encoding="utf-8").strip() if hash_file.exists() else ""
        iw, ih = internal_size or (width, height)
        config.write_text(CONFIG.format(w=width, h=height, iw=iw, ih=ih, framerate=framerate, sandbox=int(sandbox), version=version, low=int(low_quality),
                                        particles=0 if low_quality else 1), encoding="utf-8")
    settings: dict[str, Value] = {
        "noita_rl._version": 2.0,  # mod_settings_version in mod/settings.lua
        "noita_rl.mode": "agent",
        "noita_rl.play_course": str(slot),
        "noita_rl.agent_overlay": overlay,
    }
    blueprints = [room_blueprint(room) for room in rooms]
    if not blueprints:
        raise ValueError("A course needs at least one room")
    settings[f"noita_rl.course_slot_{slot}"] = ",".join(name for name, _ in blueprints)
    settings.update({f"noita_rl.room_{name}": text for name, text in blueprints})
    settings.update(extra or {})
    write_mod_settings(save00 / "mod_settings.bin", settings)
