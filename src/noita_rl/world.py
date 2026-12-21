"""Noita's real game as an environment, to check whether skills learned in rooms carry over.

Each episode is a new game (vanilla terrain, enemies and loadout) from the normal start,
played until the player dies or the time is up (mod/files/agent/world.lua). The agent sees
exactly the observation it gets in rooms. There is no reward: info["depth"] says how many
pixels below the spawn point it got underground, and info["biome"] where that was.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import gymnasium as gym

from noita_rl.env import HeadlessNoitaEnv

STATS_FILE = "noita_rl_world.txt"  # NoitaWorld.STATS_FILE


class WorldNoitaEnv(HeadlessNoitaEnv):
    """Headless Noita in the real game. Episodes play world seeds seed, seed + 1, ...;
    reset(options={"world_seed": N}) plays world N."""

    def __init__(self, *, seconds: int = 180, seed: int = 1, **kwargs: Any) -> None:
        super().__init__(rooms=("flat",), **kwargs)  # the room is never built in this mode
        self.seconds = seconds
        self.world_seed = seed - 1
        self._last_stats: dict[str, Any] = {}

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        gym.Env.reset(self, seed=seed)
        self.world_seed = int((options or {}).get("world_seed", self.world_seed + 1))
        self.instance.settings.update({
            "noita_rl.mode": "world", "noita_rl.world_seed": float(self.world_seed),
            "noita_rl.world_frames": float(self.seconds * 60)})
        self._needs_reset = True
        self._connect(restart=False)  # closes the last game and starts a new one
        self._last_stats = {"depth": 0.0, "biome": ""}
        packet = self.channel.read(self.channel.seq, self.step_timeout_s, alive=self._alive)[1]
        self._packet, self._needs_reset = packet, False
        return self._observe(packet), self._info(packet)

    def _cut_short(self, previous, reason: str):
        # A crash has already started a new game by now, so report the old game's depth.
        result = super()._cut_short(previous, reason)
        result[-1].update(self._last_stats)
        return result

    def _transition(self, previous, packet):
        result = super()._transition(previous, packet)
        self._last_stats = {key: result[-1][key] for key in ("depth", "biome")}
        return result

    def _info(self, packet, elapsed_frames: int = 0) -> dict[str, Any]:
        info = super()._info(packet, elapsed_frames)
        info["world_seed"] = self.world_seed
        try:
            text = (Path(self.instance.channel_dir) / STATS_FILE).read_text(encoding="utf-8")
            stats = dict(line.split("=", 1) for line in text.splitlines())
            info["depth"], info["biome"] = float(stats["depth"]), stats["biome"]
        except (OSError, KeyError, ValueError):  # not written yet
            info["depth"], info["biome"] = 0.0, ""
        return info
