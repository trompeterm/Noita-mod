"""MLflow logging, against a fake mlflow: what gets sent, and that failures never stop training."""
import sys
from types import SimpleNamespace

import pytest

from noita_rl.training.logger import RunLogger


class FakeClient:
    runs: dict = {}
    broken = False

    def get_experiment_by_name(self, name):
        return SimpleNamespace(experiment_id="1")

    def create_run(self, experiment_id, run_name, tags):
        self.runs["r"] = {"name": run_name, "tags": tags, "params": {}, "metrics": [], "status": "RUNNING"}
        return SimpleNamespace(info=SimpleNamespace(run_id="r"))

    def log_batch(self, run_id, metrics, params):
        if self.broken:
            raise OSError("database is locked")
        self.runs[run_id]["metrics"] += metrics
        self.runs[run_id]["params"].update(dict(params))

    def set_terminated(self, run_id, status):
        self.runs[run_id]["status"] = status


@pytest.fixture
def mlflow(monkeypatch):
    monkeypatch.setattr(FakeClient, "runs", {})
    monkeypatch.setattr(FakeClient, "broken", False)
    entities = SimpleNamespace(Metric=lambda key, value, when, step: (step, key, value), Param=lambda k, v: (k, v))
    monkeypatch.setitem(sys.modules, "mlflow", SimpleNamespace(MlflowClient=FakeClient, entities=entities))
    monkeypatch.setitem(sys.modules, "mlflow.entities", entities)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "sqlite:///unused.db")
    return FakeClient


def train(folder):
    logger = RunLogger(folder, quiet=True)
    logger.write_config({"agent": "ppo", "agent_params": {"gamma": 0.9}, "actions": [["left"]]})
    logger.episode({"is_success": True}, 4.0, 10, 5)
    logger.episode({"is_success": False}, 0.0, 10, 8)
    logger.metrics(10, {"loss": 0.5})
    logger.close("KILLED")


def test_settings_and_curves_reach_mlflow(mlflow, tmp_path):
    train(tmp_path / "my-run")
    run = mlflow.runs["r"]
    assert run["name"] == "my-run" and run["status"] == "KILLED"
    assert run["params"] == {"agent": "ppo", "agent_params.gamma": "0.9"}
    assert sorted(run["metrics"]) == [(10, "loss", 0.5), (10, "mean_return", 2.0), (10, "success_rate", 0.5)]


def test_a_broken_database_does_not_stop_the_run(mlflow, tmp_path, capsys):
    mlflow.broken = True
    train(tmp_path / "run")
    assert capsys.readouterr().out.count("MLflow logging is off") == 1
    assert "10,loss,0.5" in (tmp_path / "run/metrics.csv").read_text()


def test_nothing_is_sent_without_a_tracking_uri(mlflow, tmp_path, monkeypatch):
    monkeypatch.delenv("MLFLOW_TRACKING_URI")
    train(tmp_path / "run")
    assert mlflow.runs == {}
