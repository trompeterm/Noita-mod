from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

NOITA_DIR = Path("C:/Program Files (x86)/Steam/steamapps/common/Noita")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NOITA_RL_", extra="ignore")

    noita_exe: Path = NOITA_DIR / "noita.exe"
    mod_source: Path = Field(default_factory=lambda: Path(__file__).resolve().parents[2] / "mod")
    mod_install: Path = NOITA_DIR / "mods" / "noita_rl"
    window_title: str = "Noita"
    action_repeat: int = 4
    launch_timeout_s: float = 90.0
    step_timeout_s: float = 5.0
    frame_wait_s: float = 0.05
