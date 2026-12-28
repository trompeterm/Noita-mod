from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

from noita_rl.game.modsettings import Value, write_mod_settings

MOD_CONFIG = """<Mods>
  <Mod enabled="1" name="noita_rl" settings_fold_open="0" workshop_item_id="0" >
  </Mod>
</Mods>
"""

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


def room_blueprint(room: str) -> tuple[str, str]:
    if room.startswith("NRL1;"):
        name = "level"
        for record in room.split(";"):
            if record.startswith("name "):
                name = record.split(" ", 1)[1]
                break
        return name, room
    if room.startswith(("NRE1:", "NRE2:", "NRE3:")):
        name = room.rsplit(":", 1)[-1] if room.startswith(("NRE2:", "NRE3:")) else "room"
        return name, room
    msg = f"Expected NRE or NRL1 blueprint, got {room[:40]!r}"
    raise ValueError(msg)


_MAX_SAVE_SLOT = 9


def provision(  # noqa: PLR0913
    userdata: Path,
    rooms: "Sequence[str]",
    *,
    slot: int = 1,
    overlay: bool = False,
    width: int = 1280,
    height: int = 720,
    extra: dict[str, Value] | None = None,
    game_dir: Path | None = None,
    low_quality: bool = True,
    internal_size: tuple[int, int] | None = None,
    framerate: int = 60,
    sandbox: bool = True,
) -> None:
    if not 1 <= slot <= _MAX_SAVE_SLOT:
        msg = f"slot must be 1..{_MAX_SAVE_SLOT}"
        raise ValueError(msg)
    save00, shared = Path(userdata) / "save00", Path(userdata) / "save_shared"
    save00.mkdir(parents=True, exist_ok=True)
    shared.mkdir(parents=True, exist_ok=True)
    (save00 / "mod_config.xml").write_text(MOD_CONFIG, encoding="utf-8")
    config = shared / "config.xml"
    if not config.exists():
        hash_file = Path(game_dir or userdata) / "_version_hash.txt"
        version = hash_file.read_text(encoding="utf-8").strip() if hash_file.exists() else ""
        iw, ih = internal_size or (width, height)
        config.write_text(
            CONFIG.format(
                w=width,
                h=height,
                iw=iw,
                ih=ih,
                framerate=framerate,
                sandbox=int(sandbox),
                version=version,
                low=int(low_quality),
                particles=0 if low_quality else 1,
            ),
            encoding="utf-8",
        )
    settings: dict[str, Value] = {
        "noita_rl._version": 2.0,
        "noita_rl.mode": "agent",
        "noita_rl.world": "skills",
        "noita_rl.play_course": str(slot),
        "noita_rl.agent_overlay": overlay,
    }
    blueprints = [room_blueprint(room) for room in rooms]
    if not blueprints:
        msg = "A course needs at least one room"
        raise ValueError(msg)
    settings[f"noita_rl.course_slot_{slot}"] = ",".join(name for name, _ in blueprints)
    settings.update({f"noita_rl.room_{name}": text for name, text in blueprints})
    settings.update(extra or {})
    write_mod_settings(save00 / "mod_settings.bin", settings)
