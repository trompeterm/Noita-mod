import csv
import json
from collections import deque
from pathlib import Path
from typing import Any, TextIO

from noita_rl.journal.tracking import episode_metrics, tracked_run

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
    "in_workshop",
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
        self._episodes_file: TextIO | None = None
        self._episodes: csv.DictWriter | None = None
        self._metrics_file = (self.output / "metrics.csv").open("a", newline="", encoding="utf-8")
        self._metrics = csv.writer(self._metrics_file)
        if self._metrics_file.tell() == 0:
            self._metrics.writerow(["step", "key", "value"])

    def _episodes_writer(self) -> tuple[csv.DictWriter, TextIO]:
        if self._episodes is None or self._episodes_file is None:
            self._episodes_file = (self.output / "episodes.csv").open(
                "a", newline="", encoding="utf-8"
            )
            self._episodes = csv.DictWriter(self._episodes_file, fieldnames=EPISODE_FIELDS)
            if self._episodes_file.tell() == 0:
                self._episodes.writeheader()
        return self._episodes, self._episodes_file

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
            "in_workshop": info.get("in_workshop", ""),
            "completed_courses": info.get("completed_courses", ""),
        }
        writer, file = self._episodes_writer()
        writer.writerow(row)
        file.flush()
        if not self.quiet:
            rate = sum(self.recent) / len(self.recent)
            print(
                f"step {step} | room {row['room']}/{row['room_count']} | "
                f"episode {self.episodes}: {row['reason']} | return {episode_return:.3f} | "
                f"depth {row['depth']} | game time {row['game_seconds']:.1f}s | "
                f"success {rate:.0%} over last {len(self.recent)}",
                flush=True,
            )
            if info.get("course_complete"):
                print(
                    f"Course completed {info.get('completed_courses')} time(s); back to room 1.",
                    flush=True,
                )

    def metrics(self, step: int, values: dict[str, Any]) -> None:
        for key, value in sorted(values.items()):
            if isinstance(value, (int, float)):
                self._metrics.writerow([step, key, value])
        self._metrics_file.flush()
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
        if self._episodes_file is not None:
            self._episodes_file.close()
        self._metrics_file.close()
        if self._mlflow:
            self._mlflow.close(status)
