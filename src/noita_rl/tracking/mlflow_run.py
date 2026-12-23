"""Optional MLflow logging (local file store at ./mlruns by default)."""

from __future__ import annotations

import json
import os
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from noita_rl.tracking.aggregates import episode_row_from_info, log_aggregate_metrics

EXPERIMENT = "noita-rl"
DEFAULT_URI = "file:./mlruns"
AGGREGATE_EVERY = 50


def _mlflow():
    try:
        import mlflow
    except ImportError:
        return None
    return mlflow


def _flatten_params(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in data.items():
        path = f"{prefix}{key}" if not prefix else f"{prefix}.{key}"
        if isinstance(value, dict):
            out.update(_flatten_params(value, path))
        elif value is None:
            continue
        elif isinstance(value, (list, tuple)):
            out[path] = json.dumps(value)
        else:
            out[path] = str(value)
    return out


@dataclass
class EpisodeMetrics:
    rows: deque = field(default_factory=lambda: deque(maxlen=500))


class RunTracker:
    """Training run: log metrics during training and artifacts at the end."""

    def __init__(self, run_dir: Path, config: dict, *, resumed_from: str | None = None) -> None:
        self.run_dir = Path(run_dir)
        self.config = config
        self.mlflow = _mlflow()
        self.active = False
        self._episode = 0
        self._episodes_since_agg = 0
        self._metrics = EpisodeMetrics()
        self._started = time.monotonic()
        self._steps_logged = 0
        if self.mlflow is None:
            print("MLflow not installed; CSV logging only. Use: uv sync --extra tracking", flush=True)
            return
        os.environ.setdefault("MLFLOW_TRACKING_URI", DEFAULT_URI)
        self.mlflow.set_experiment(EXPERIMENT)
        self.mlflow.start_run(run_name=self.run_dir.name)
        params = _flatten_params({k: v for k, v in config.items() if k != "actions"})
        if resumed_from:
            self.mlflow.set_tag("resumed_from", resumed_from)
        self.mlflow.log_params(params)
        self.active = True

    def log_metrics(self, step: int, values: dict[str, Any]) -> None:
        if not self.active:
            return
        for key, value in values.items():
            if isinstance(value, (int, float)):
                self.mlflow.log_metric(key.replace("/", "_"), float(value), step=step)

    def record_episode(self, info: dict, episode_return: float, length: int, step: int) -> None:
        if not self.active:
            return
        self._episode += 1
        row = episode_row_from_info(info, episode_return, length, step, self._episode)
        self._metrics.rows.append(row)
        self.mlflow.log_metric("episode_return", float(episode_return), step=step)
        self.mlflow.log_metric("episode_success", 1.0 if info.get("is_success") else 0.0, step=step)
        if info.get("damage_taken") is not None:
            self.mlflow.log_metric("episode_damage_taken", float(info["damage_taken"]), step=step)
        self._episodes_since_agg += 1
        if self._episodes_since_agg >= AGGREGATE_EVERY:
            self._episodes_since_agg = 0
            log_aggregate_metrics(list(self._metrics.rows), step, self._log)

    def _log(self, key: str, value: float, step: int) -> None:
        self.mlflow.log_metric(key.replace("/", "_"), value, step=step)

    def finish(self) -> None:
        if not self.active:
            return
        episodes_csv = self.run_dir / "episodes.csv"
        rows = list(self._metrics.rows)
        if rows:
            step = int(rows[-1]["step"])
            log_aggregate_metrics(rows, step, self._log)
        elapsed = max(time.monotonic() - self._started, 1e-6)
        if rows:
            step = int(rows[-1]["step"])
            self.mlflow.log_metric("steps_per_second", step / elapsed, step=step)
        self._log_plots(episodes_csv)
        self.mlflow.end_run()

    def close(self) -> None:
        if self.active:
            self.mlflow.end_run()

    def _log_plots(self, episodes_csv: Path) -> None:
        from noita_rl.tracking import plots

        for name, maker in (
            ("success_vs_steps.png", lambda: plots.success_vs_steps(episodes_csv)),
            ("success_by_difficulty.png", lambda: plots.difficulty_bars(episodes_csv)),
            ("benchmark_curve.png", lambda: plots.benchmark_curve(self.run_dir)),
        ):
            data = maker()
            if data:
                artifact = self.run_dir / ".mlflow_plots"
                artifact.mkdir(parents=True, exist_ok=True)
                path = artifact / name
                path.write_bytes(data)
                self.mlflow.log_artifact(str(path), artifact_path="plots")


def start_training_run(run_dir: Path, config: dict, *, resumed_from: str | None = None) -> RunTracker | None:
    return RunTracker(run_dir, config, resumed_from=resumed_from)


class _EvalTracker:
    def __init__(self, name: str, params: dict, parent_run_id: str | None = None) -> None:
        self.mlflow = _mlflow()
        self.active = False
        self.name = name
        if self.mlflow is None:
            return
        os.environ.setdefault("MLFLOW_TRACKING_URI", DEFAULT_URI)
        self.mlflow.set_experiment(EXPERIMENT)
        if parent_run_id:
            self.mlflow.start_run(run_name=name, nested=True)
        else:
            self.mlflow.start_run(run_name=name)
        self.mlflow.log_params(_flatten_params(params))
        self.active = True

    def finish_evaluation(self, results: list[dict], video_dir: Path | None = None) -> None:
        if not self.active:
            return
        if results:
            successes = sum(r["is_success"] for r in results)
            self.mlflow.log_metric("eval_success_rate", successes / len(results))
            self.mlflow.log_metric("eval_mean_return", sum(r["return"] for r in results) / len(results))
        if video_dir:
            self._log_videos(video_dir)
        self.mlflow.end_run()

    def finish_benchmark(self, results: dict, video_dir: Path | None = None) -> None:
        if not self.active:
            return
        for mode, payload in results.get("policies", {}).items():
            score = payload.get("score")
            if score is not None:
                self.mlflow.log_metric(f"benchmark_{mode}", float(score))
        if video_dir:
            self._log_videos(video_dir)
        self.mlflow.end_run()

    def close(self) -> None:
        if self.active:
            self.mlflow.end_run()

    def _log_videos(self, video_dir: Path) -> None:
        vdir = Path(video_dir) / "videos"
        if not vdir.is_dir():
            return
        for path in sorted(vdir.rglob("*.mp4"))[:24]:
            try:
                self.mlflow.log_artifact(str(path), artifact_path="videos")
            except OSError:
                pass


def _parent_run_id(checkpoint: Path | None) -> str | None:
    if checkpoint is None:
        return None
    mlflow = _mlflow()
    if mlflow is None:
        return None
    run_dir = next((p for p in (checkpoint, checkpoint.parent, checkpoint.parent.parent)
                    if (p / "config.json").is_file()), None)
    if run_dir is None:
        return None
    os.environ.setdefault("MLFLOW_TRACKING_URI", DEFAULT_URI)
    client = mlflow.tracking.MlflowClient()
    experiment = client.get_experiment_by_name(EXPERIMENT)
    if experiment is None:
        return None
    for run in client.search_runs(experiments=[experiment.experiment_id],
                                  filter_string=f"tags.mlflow.runName = '{run_dir.name}'", max_results=1):
        return run.info.run_id
    return None


def start_evaluation_run(checkpoint: Path, env_name: str, config: dict) -> _EvalTracker:
    parent = _parent_run_id(checkpoint)
    return _EvalTracker(f"evaluate_{checkpoint.name}", {"env": env_name, "checkpoint": str(checkpoint), **config},
                        parent_run_id=parent)


def start_benchmark_run(checkpoint: Path | None, suite: str, config: dict | None) -> _EvalTracker:
    parent = _parent_run_id(checkpoint)
    name = f"benchmark_{suite}_{checkpoint.name if checkpoint else 'scripted'}"
    return _EvalTracker(name, {"suite": suite, "checkpoint": str(checkpoint or ""), **(config or {})},
                        parent_run_id=parent)