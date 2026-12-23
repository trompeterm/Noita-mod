import csv
import getpass
import json
import os
import time
from collections import deque
from pathlib import Path
from typing import Any

from noita_rl.journal import plots

try:
    from mlflow import MlflowClient
    from mlflow.entities import Metric, Param
except ImportError:
    MlflowClient = None  # type: ignore[misc, assignment]
    Metric = Param = None  # type: ignore[misc, assignment]

EXPERIMENT = "noita-rl"


def flatten(config: dict[str, Any], prefix: str = "") -> dict[str, str]:
    flat = {}
    for key, value in config.items():
        if isinstance(value, dict):
            flat.update(flatten(value, f"{prefix}{key}."))
        else:
            flat[prefix + key] = str(value)[:500]
    return flat


class MlflowRun:
    def __init__(self, output: Path, *, tags: dict[str, str] | None = None) -> None:
        self.output = Path(output)
        self.run_id = None
        self.client = None
        if MlflowClient is None:
            self._give_up(ImportError("mlflow is not installed (uv sync --extra tracking)"))
            return
        try:
            self.client = MlflowClient()
            experiment_id = self._experiment_id()
            env = os.environ
            described = {
                "mlflow.user": env.get("NOITA_USER") or getpass.getuser(),
                "git_commit": env.get("NOITA_GIT", ""),
                "slurm_job": env.get("NOITA_JOB", ""),
                "folder": env.get("NOITA_RUN_DIR") or str(Path(output).resolve()),
                **(tags or {}),
            }
            self.run_id = self.client.create_run(
                experiment_id,
                run_name=Path(output).name,
                tags={k: v for k, v in described.items() if v},
            ).info.run_id
        except (OSError, RuntimeError, ValueError) as error:
            self._give_up(error)

    def _experiment_id(self) -> str:
        experiment = self.client.get_experiment_by_name(EXPERIMENT)
        if experiment is None:
            try:
                return self.client.create_experiment(EXPERIMENT)
            except (OSError, RuntimeError, ValueError):
                experiment = self.client.get_experiment_by_name(EXPERIMENT)
                if experiment is None:
                    raise
        return experiment.experiment_id

    def _give_up(self, error: Exception) -> None:
        print(
            f"MLflow logging is off for this run ({type(error).__name__}: {error}); "
            "training continues.",
            flush=True,
        )
        self.run_id = None

    def config(self, config: dict[str, Any]) -> None:
        from_config = flatten({k: v for k, v in config.items() if k != "actions"})
        self._batch(params=from_config)

    def metrics(self, values: list[tuple[int, str, float]], when: float | None = None) -> None:
        self._batch(metrics=values, when=when)

    def _batch(
        self,
        params: dict[str, str] | None = None,
        metrics: tuple[tuple[int, str, float], ...] = (),
        when: float | None = None,
    ) -> None:
        if self.run_id is None or self.client is None or Metric is None or Param is None:
            return
        try:
            now = int((when or time.time()) * 1000)
            rows = [Metric(key, float(value), now, int(step)) for step, key, value in metrics]
            for start in range(0, max(len(rows), 1), 1000):
                self.client.log_batch(
                    self.run_id,
                    metrics=rows[start : start + 1000],
                    params=[Param(k, v) for k, v in (params or {}).items()],
                )
        except (OSError, RuntimeError, ValueError) as error:
            self._give_up(error)

    def _log_plots(self) -> None:
        if self.run_id is None or self.client is None:
            return
        artifacts = (
            ("success_vs_steps.png", plots.success_vs_steps(self.output / "episodes.csv")),
            ("success_by_difficulty.png", plots.difficulty_bars(self.output / "episodes.csv")),
            ("benchmark_curve.png", plots.benchmark_curve(self.output)),
        )
        folder = self.output / ".mlflow_plots"
        folder.mkdir(parents=True, exist_ok=True)
        for name, payload in artifacts:
            if payload is None:
                continue
            path = folder / name
            path.write_bytes(payload)
            self.client.log_artifact(self.run_id, str(path), artifact_path="plots")

    def close(self, status: str = "FINISHED") -> None:
        if self.run_id is None or self.client is None:
            return
        try:
            self._log_plots()
            self.client.set_terminated(self.run_id, status)
        except (OSError, RuntimeError, ValueError) as error:
            self._give_up(error)
        self.run_id = None


def tracked_run(output: Path, *, tags: dict[str, str] | None = None) -> MlflowRun | None:
    return MlflowRun(output, tags=tags) if os.environ.get("MLFLOW_TRACKING_URI") else None


def import_run(folder: Path, user: str = "") -> str | None:
    folder = Path(folder).resolve()
    if already := imported_id(folder):
        return already
    run = MlflowRun(
        folder,
        tags={"folder": str(folder), "imported": "true", **({"mlflow.user": user} if user else {})},
    )
    run.config(json.loads((folder / "config.json").read_text(encoding="utf-8")))
    with (folder / "metrics.csv").open(encoding="utf-8", newline="") as file:
        rows = [(int(r["step"]), r["key"], float(r["value"])) for r in csv.DictReader(file)]
    recent: deque[tuple[bool, float]] = deque(maxlen=100)
    with (folder / "episodes.csv").open(encoding="utf-8", newline="") as file:
        for number, row in enumerate(csv.DictReader(file), 1):
            recent.append((row["is_success"] == "True", float(row["return"])))
            if number % 25 == 0:
                rows += [
                    (int(row["step"]), key, value) for key, value in episode_metrics(recent).items()
                ]
    run.metrics(rows, when=(folder / "metrics.csv").stat().st_mtime)
    run_id = run.run_id
    run.close()
    return run_id


def imported_id(folder: Path) -> str | None:
    if MlflowClient is None:
        return None
    client = MlflowClient()
    experiment = client.get_experiment_by_name(EXPERIMENT)
    if experiment is None:
        return None
    found = client.search_runs(
        [experiment.experiment_id],
        f"tags.folder = '{folder}' and attributes.status = 'FINISHED'",
    )
    return found[0].info.run_id if found else None


def episode_metrics(recent: list[tuple[bool, float]]) -> dict[str, float]:
    return {
        "success_rate": sum(s for s, _ in recent) / len(recent),
        "mean_return": sum(r for _, r in recent) / len(recent),
    }
