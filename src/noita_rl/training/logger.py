"""Everything a run writes, in one place.

    runs/<run>/
      config.json        the resolved experiment config (what exactly was run)
      episodes.csv       one row per finished episode (room, result, return, length, ...)
      metrics.csv        one row per logged value from update(): step, key, value
      checkpoints/step_N/  periodic checkpoints;  latest/  the final one
"""

from __future__ import annotations

import csv
import json
from collections import deque
from pathlib import Path
from typing import Any

EPISODE_FIELDS = ["episode", "step", "room", "room_count", "reason", "is_success", "return",
                  "length", "game_seconds", "completed_courses",
                  # what was played: the room, and with a curriculum the task it came from
                  "room_name", "track", "difficulty", "task_seed", "curriculum_version",
                  # the skills track: what the level taught and how mixed and natural it was
                  "skill", "mix", "natural", "replay", "room_try", "room_done",
                  "hp_start", "hp_end", "hp_min", "damage_taken", "gold",
                  # the real world (noita-world): underground depth (the benchmark's score), all depth
                  "depth", "surface_depth", "biome"]


def read_rows(path: Path) -> list[dict[str, str]]:
    """episodes.csv rows, tolerating damage: NUL bytes (holes a shared NFS home directory
    can leave in a file being appended to) are dropped, and rows they cut are skipped."""
    text = Path(path).read_text(encoding="utf-8", errors="replace").replace("\x00", "")
    rows = list(csv.DictReader(text.splitlines()))
    good = []
    for row in rows:
        try:
            int(row.get("step") or "")
        except ValueError:
            continue
        if None not in row and row.get("is_success") in ("True", "False"):
            good.append(row)
    return good


class _AppendCsv:
    """Each write opens, appends and closes the file. A handle held open for hours on an NFS
    home directory (Rosie) has left runs of zero bytes in place of rows; open-to-close
    writes get NFS's close-to-open consistency."""

    def __init__(self, path: Path, header: list[str]) -> None:
        self.path = path
        if not path.is_file() or path.stat().st_size == 0:
            self.write([header])

    def write(self, rows: list[list[Any]]) -> None:
        with self.path.open("a", newline="", encoding="utf-8") as file:
            csv.writer(file).writerows(rows)


class RunLogger:
    def __init__(self, output: Path, *, quiet: bool = False, window: int = 100) -> None:
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        self.quiet = quiet
        self.episodes = 0
        self.recent = deque(maxlen=window)
        path = self.output / "episodes.csv"
        fields = EPISODE_FIELDS
        if path.is_file() and path.stat().st_size:  # resuming: keep the columns it already has
            with path.open(newline="", encoding="utf-8") as existing:
                fields = next(csv.reader(existing), EPISODE_FIELDS)
        self._fields = fields
        self._episodes = _AppendCsv(path, fields)
        self._metrics = _AppendCsv(self.output / "metrics.csv", ["step", "key", "value"])

    def write_config(self, config: dict[str, Any]) -> None:
        (self.output / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")

    def episode(self, info: dict[str, Any], episode_return: float, length: int, step: int) -> None:
        self.episodes += 1
        success = bool(info.get("is_success", False))
        self.recent.append(success)
        row = {
            "episode": self.episodes, "step": step, "room": info.get("room", ""),
            "room_count": info.get("room_count", ""), "reason": info.get("reason", ""),
            "is_success": success, "return": round(float(episode_return), 6), "length": length,
            "game_seconds": round(info.get("steps", 0) / 60, 3),
            "completed_courses": info.get("completed_courses", ""),
            **{key: info.get(key, "") for key in ("room_name", "track", "difficulty", "task_seed",
                                                  "curriculum_version", "skill", "mix", "natural", "replay",
                                                  "room_try", "room_done", "hp_start", "hp_end", "hp_min",
                                                  "damage_taken", "gold")},
        }
        world = info.get("world")
        if world:
            row["depth"] = round(float(world.get("underground_depth", 0.0)), 1)
            row["surface_depth"] = round(float(world.get("max_depth", 0.0)), 1)
            row["biome"] = world.get("deepest_biome", "")
        self._episodes.write([[row.get(field, "") for field in self._fields]])
        if not self.quiet:
            rate = sum(self.recent) / len(self.recent)
            where = (f"{row['room_name']} (d {row['difficulty']:.2f})" if row["track"] != ""
                     else f"{row['room_name']} depth {row['depth']:.0f}" if world
                     else f"room {row['room']}/{row['room_count']}")
            print(f"step {step} | {where} | episode {self.episodes}: "
                  f"{row['reason']} | return {episode_return:.3f} | game time {row['game_seconds']:.1f}s | "
                  f"success {rate:.0%} over last {len(self.recent)}", flush=True)
            if info.get("course_complete") and row["track"] == "":  # a curriculum has no course to finish
                print(f"Course completed {info.get('completed_courses')} time(s); back to room 1.", flush=True)

    def metrics(self, step: int, values: dict[str, Any]) -> None:
        self._metrics.write([[step, key, value] for key, value in sorted(values.items())
                             if isinstance(value, (int, float))])

    @property
    def success_rate(self) -> float:
        return sum(self.recent) / len(self.recent) if self.recent else 0.0

    def close(self) -> None:
        pass  # nothing held open
