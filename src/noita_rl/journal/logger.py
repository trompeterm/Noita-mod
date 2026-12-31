import csv
import json
import zlib
from base64 import b64encode
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Sequence

from noita_rl.journal.tracking import episode_metrics, tracked_run
from noita_rl.spaces import AgentPacket, Stain, Terrain

_RAY_RIGHT = 0
_RAY_DOWN_RIGHT = 3
_RAY_DOWN = 4
_RAY_LEFT = 8
_STAIN_BITS = (Stain.WET, Stain.OIL, Stain.TOXIC, Stain.FIRE)


class _AppendCsv:
    def __init__(self, path: Path, header: list[str]) -> None:
        self.path = path
        if not path.is_file() or path.stat().st_size == 0:
            self.write([header])

    def write(self, rows: list[list[Any]]) -> None:
        with self.path.open("a", newline="", encoding="utf-8") as file:
            csv.writer(file).writerows(rows)


TRACE_FIELDS = [
    "step",
    "env",
    "episode",
    "attempt",
    "steps",
    "x",
    "y",
    "vx",
    "vy",
    "hp",
    "max_hp",
    "mana",
    "mana_max",
    "gold",
    "depth",
    "biome_id",
    "held_slot",
    "held_kind",
    "wand_spells",
    "stains",
    "air",
    "flight",
    "on_ground",
    "in_workshop",
    "enemies_alive",
    "enemy_dx",
    "enemy_dy",
    "enemy_hp",
    "gold_left",
    "gold_dx",
    "gold_dy",
    "ray_right",
    "ray_down",
    "ray_down_right",
    "ray_left",
    "liquid_down",
    "move",
    "vert",
    "aim_bin",
    "aim_r",
    "fire",
    "alt",
    "wand",
    "shop",
    "reward",
    "episode_return",
    "buttons",
    "reason",
    "terminal",
    "terrain",
]
_TRACE_FLUSH = 256
_TERRAIN_FRAMES = 16


def _stain_names(stains: int) -> str:
    names = [bit.name.lower() for bit in _STAIN_BITS if stains & int(bit)]
    return "+".join(names)


def _terrain(packet: AgentPacket) -> str:
    if packet.steps % _TERRAIN_FRAMES >= _TERRAIN_FRAMES // 4:
        return ""
    kinds = (cell % 16 for cell in packet.terrain)
    cells = bytes(2 if k >= Terrain.SOLID else int(k >= Terrain.WATER) for k in kinds)
    return b64encode(zlib.compress(cells)).decode()


def _ray(values: list[float] | tuple[float, ...], index: int) -> float | str:
    if index >= len(values):
        return ""
    return round(float(values[index]), 3)


def _nearest(targets: list) -> tuple[float, float, float] | tuple[str, str, str]:
    best: tuple[float, float, float] | None = None
    best_d = 1e9
    for target in targets:
        dist = (float(target.dx) ** 2 + float(target.dy) ** 2) ** 0.5
        if dist < best_d:
            best_d = dist
            best = (
                round(float(target.dx), 2),
                round(float(target.dy), 2),
                round(float(target.hp), 3),
            )
    if best is None:
        return ("", "", "")
    return best


def _head(action: "Sequence[int] | None", index: int) -> int | str:
    if action is None:
        return ""
    if len(action) <= index:
        return ""
    return int(action[index])


EPISODE_FIELDS = [
    "episode",
    "step",
    "room",
    "room_count",
    "skill",
    "difficulty",
    "seed",
    "start",
    "mix",
    "reason",
    "is_success",
    "return",
    "length",
    "game_seconds",
    "completed_courses",
    "depth",
    "biome_id",
    "held_slot",
    "held_kind",
    "in_workshop",
    "x",
    "y",
    "hp",
    "gold",
    "stains",
    "own_kills",
    "own_damage",
    "hp_start",
    "hp_end",
    "hp_min",
    "damage_taken",
]


class RunLogger:
    def __init__(
        self,
        output: Path,
        *,
        quiet: bool = False,
        window: int = 100,
        tags: dict[str, str] | None = None,
    ) -> None:
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        self.quiet = quiet
        self.episodes = 0
        self.recent = deque(maxlen=window)
        self._recent_returns = deque(maxlen=window)
        self._mlflow = tracked_run(self.output, tags=tags)
        path = self.output / "episodes.csv"
        fields = EPISODE_FIELDS
        if path.is_file() and path.stat().st_size:
            with path.open(newline="", encoding="utf-8") as existing:
                fields = next(csv.reader(existing), EPISODE_FIELDS)
        self._fields = fields
        self._episodes = _AppendCsv(path, fields)
        self._metrics = _AppendCsv(self.output / "metrics.csv", ["step", "key", "value"])
        self._trace = _AppendCsv(self.output / "trace.csv", TRACE_FIELDS)
        self._trace_rows: list[list[Any]] = []

    def write_config(self, config: dict[str, Any]) -> None:
        (self.output / "config.json").write_text(
            json.dumps(config, indent=2) + "\n", encoding="utf-8"
        )
        if self._mlflow:
            self._mlflow.config(config)

    def episode(self, info: dict[str, Any], episode_return: float, length: int, step: int) -> None:
        self.episodes += 1
        success = bool(info.get("is_success", False))
        self.recent.append(success)
        self._recent_returns.append(float(episode_return))
        row = {
            "episode": self.episodes,
            "step": step,
            "room": info.get("room_name", info.get("room", "")),
            "room_count": info.get("room_count", ""),
            "skill": info.get("skill", ""),
            "difficulty": info.get("difficulty", ""),
            "seed": info.get("seed", ""),
            "start": info.get("start", ""),
            "mix": info.get("mix", ""),
            "reason": info.get("reason", ""),
            "is_success": success,
            "return": round(float(episode_return), 6),
            "length": length,
            "game_seconds": round(info.get("steps", 0) / 60, 3),
            "depth": info.get("depth", ""),
            "biome_id": info.get("biome_id", ""),
            "held_slot": info.get("held_slot", ""),
            "held_kind": info.get("held_kind", ""),
            "in_workshop": info.get("in_workshop", ""),
            "completed_courses": info.get("completed_courses", ""),
            "x": round(float(info["x"]), 2) if "x" in info else "",
            "y": round(float(info["y"]), 2) if "y" in info else "",
            "hp": round(float(info["hp"]), 3) if "hp" in info else "",
            "gold": info.get("gold", ""),
            "stains": _stain_names(int(info["stains"])) if "stains" in info else "",
            "hp_start": info.get("hp_start", ""),
            "hp_end": info.get("hp_end", ""),
            "hp_min": info.get("hp_min", ""),
            "damage_taken": info.get("damage_taken", ""),
        }
        packet = info.get("telemetry")
        if isinstance(packet, AgentPacket):
            row.update(
                {
                    "depth": packet.depth,
                    "biome_id": packet.biome_id,
                    "held_slot": packet.held_slot,
                    "held_kind": packet.held_kind.name,
                    "x": round(packet.x, 2),
                    "y": round(packet.y, 2),
                    "hp": round(packet.hp, 3),
                    "gold": packet.gold,
                    "stains": _stain_names(packet.stains),
                    "own_kills": packet.own_kills,
                    "own_damage": packet.own_damage,
                }
            )
        self._episodes.write([[row.get(field, "") for field in self._fields]])
        self._flush_trace()
        if not self.quiet:
            rate = sum(self.recent) / len(self.recent)
            print(
                f"step {step} | room {row['room']}/{row['room_count']} | "
                f"episode {self.episodes}: {row['reason']} | return {episode_return:.3f} | "
                f"depth {row['depth']} y {row['y']} | game time {row['game_seconds']:.1f}s | "
                f"success {rate:.0%} over last {len(self.recent)}",
                flush=True,
            )
            if info.get("course_complete"):
                print(
                    f"Course completed {info.get('completed_courses')} time(s); back to room 1.",
                    flush=True,
                )

    def trace(
        self, step: int, env_id: int, info: dict[str, Any], action: "Sequence[int] | None" = None
    ) -> None:
        packet = info.get("telemetry")
        if not isinstance(packet, AgentPacket):
            return
        enemy_dx, enemy_dy, enemy_hp = _nearest(packet.enemies)
        gold_dx, gold_dy, _gold_hp = _nearest(packet.golds)
        row = {
            "step": step,
            "env": env_id,
            "episode": packet.episode,
            "attempt": packet.attempt,
            "steps": packet.steps,
            "x": round(packet.x, 2),
            "y": round(packet.y, 2),
            "vx": round(packet.vx, 2),
            "vy": round(packet.vy, 2),
            "hp": round(packet.hp, 3),
            "max_hp": round(packet.max_hp, 3),
            "mana": packet.mana,
            "mana_max": packet.mana_max,
            "gold": packet.gold,
            "depth": packet.depth,
            "biome_id": packet.biome_id,
            "held_slot": packet.held_slot,
            "held_kind": packet.held_kind.name,
            "wand_spells": ",".join(str(spell) for spell in packet.wand_spells if spell),
            "stains": _stain_names(packet.stains),
            "air": round(packet.air, 3),
            "flight": round(packet.flight, 3),
            "on_ground": packet.on_ground,
            "in_workshop": packet.in_workshop,
            "enemies_alive": packet.enemies_alive,
            "enemy_dx": enemy_dx,
            "enemy_dy": enemy_dy,
            "enemy_hp": enemy_hp,
            "gold_left": packet.gold_left,
            "gold_dx": gold_dx,
            "gold_dy": gold_dy,
            "ray_right": _ray(packet.rays, _RAY_RIGHT),
            "ray_down": _ray(packet.rays, _RAY_DOWN),
            "ray_down_right": _ray(packet.rays, _RAY_DOWN_RIGHT),
            "ray_left": _ray(packet.rays, _RAY_LEFT),
            "liquid_down": _ray(packet.liquid_rays, _RAY_DOWN),
            "move": _head(action, 0),
            "vert": _head(action, 1),
            "aim_bin": _head(action, 2),
            "aim_r": _head(action, 3),
            "fire": _head(action, 4),
            "alt": _head(action, 5),
            "wand": _head(action, 6),
            "shop": _head(action, 7),
            "reward": round(packet.reward, 4),
            "episode_return": round(packet.episode_return, 4),
            "buttons": "+".join(sorted(packet.buttons)) if packet.buttons else "",
            "reason": packet.reason.name.lower(),
            "terminal": packet.terminal,
            "terrain": _terrain(packet),
        }
        self._trace_rows.append([row.get(field, "") for field in TRACE_FIELDS])
        if len(self._trace_rows) >= _TRACE_FLUSH:
            self._flush_trace()

    def _flush_trace(self) -> None:
        self._trace.write(self._trace_rows)
        self._trace_rows.clear()

    def metrics(self, step: int, values: dict[str, Any]) -> None:
        self._metrics.write(
            [
                [step, key, value]
                for key, value in sorted(values.items())
                if isinstance(value, (int, float))
            ]
        )
        if self._mlflow:
            if self.recent:
                values = {
                    **values,
                    **episode_metrics(list(zip(self.recent, self._recent_returns, strict=False))),
                }
            self._mlflow.metrics(
                [
                    (step, key, value)
                    for key, value in values.items()
                    if isinstance(value, (int, float))
                ]
            )

    @property
    def success_rate(self) -> float:
        return sum(self.recent) / len(self.recent) if self.recent else 0.0

    def close(self, status: str = "FINISHED") -> None:
        self._flush_trace()
        if self._mlflow:
            self._mlflow.close(status)
