"""Plots for long-horizon rest-room optimizer experiments."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np

matplotlib.use("Agg")
from matplotlib import pyplot as plt  # noqa: E402

MODEL_ORDER = ("no_edit", "progress_heuristic", "progress_ranker", "downstream_oracle")
MODEL_LABELS = {
    "no_edit": "No edit",
    "progress_heuristic": "Progress\nheuristic",
    "progress_ranker": "Learned progress\nranker",
    "downstream_oracle": "Downstream\nreference",
}
COLORS = {
    "no_edit": "#8a8a8a",
    "progress_heuristic": "#4c956c",
    "progress_ranker": "#1976d2",
    "downstream_oracle": "#d4a017",
}


def generate_plots(output: Path) -> list[Path]:
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    outcomes = _read_jsonl(output / "outcomes.jsonl")
    training = _read_jsonl(output / "training.jsonl")
    plot_dir = output / "plots"
    plot_dir.mkdir(parents=True, exist_ok=True)
    _style()
    paths = [
        _plot_primary(manifest, plot_dir / "downstream_progress.png"),
        _plot_uplift(manifest, plot_dir / "paired_progress_uplift.png"),
        _plot_family(outcomes, plot_dir / "progress_by_rest_state.png"),
        _plot_calibration(outcomes, plot_dir / "ranker_calibration.png"),
        _plot_decisions(outcomes, plot_dir / "risk_resources_and_cost.png"),
        _plot_training(training, plot_dir / "ranker_training.png"),
    ]
    _write_index(plot_dir / "README.md", paths)
    return paths


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _style() -> None:
    plt.rcParams.update({
        "figure.dpi": 120,
        "savefig.dpi": 180,
        "savefig.bbox": "tight",
        "font.size": 9,
        "axes.titlesize": 11,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.alpha": 0.22,
        "legend.frameon": False,
    })


def _plot_primary(manifest: dict[str, Any], path: Path) -> Path:
    lookup = {(row["model"], row["split"]): row for row in manifest["summary"]}
    specs = (
        ("long_term_return", "Risk-adjusted progress return", None),
        ("reached_next_rest_rate", "Probability of reaching next rest", (0, 1.05)),
        ("mean_rest_rooms", "Mean future rest rooms reached", (0, 3.15)),
        ("death_rate", "Death probability", (0, 1.05)),
    )
    fig, axes = plt.subplots(2, 2, figsize=(11.8, 8.0))
    x = np.arange(len(MODEL_ORDER), dtype=float)
    for axis, (field, title, limits) in zip(axes.flat, specs, strict=True):
        for split, offset, marker in (("test", -0.12, "o"), ("ood", 0.12, "s")):
            means = np.asarray([lookup[(model, split)][f"{field}_mean"] for model in MODEL_ORDER])
            intervals = np.asarray([lookup[(model, split)][f"{field}_ci95"] for model in MODEL_ORDER])
            axis.errorbar(
                x + offset,
                means,
                yerr=np.vstack((means - intervals[:, 0], intervals[:, 1] - means)),
                fmt=marker,
                color="#202020" if split == "test" else "#666666",
                markerfacecolor="#202020" if split == "test" else "white",
                capsize=3,
                label="Held-out" if split == "test" else "OOD",
            )
        axis.set_title(title)
        axis.set_xticks(x, [MODEL_LABELS[model] for model in MODEL_ORDER])
        if limits:
            axis.set_ylim(*limits)
        if "rate" in field:
            axis.yaxis.set_major_formatter(lambda value, _position: f"{value:.0%}")
    axes[0, 0].legend()
    fig.suptitle("Downstream player-agent outcomes (95% hierarchical-bootstrap intervals)", y=1.01)
    fig.text(
        0.5,
        0.005,
        "The downstream reference spends branch rollouts while choosing; the other policies do not.",
        ha="center",
        color="#555555",
    )
    fig.tight_layout(rect=(0, 0.03, 1, 0.98))
    return _save(fig, path)


def _plot_uplift(manifest: dict[str, Any], path: Path) -> Path:
    lookup = {(row["model"], row["split"]): row for row in manifest["summary"]}
    models = ("progress_heuristic", "progress_ranker", "downstream_oracle")
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.5))
    specs = (
        ("return_uplift_vs_no_edit", "Paired progress-return uplift", False),
        ("next_rest_uplift_vs_no_edit", "Paired next-rest uplift", True),
    )
    x = np.arange(len(models), dtype=float)
    for axis, (field, title, percent) in zip(axes, specs, strict=True):
        for split, offset, marker in (("test", -0.12, "o"), ("ood", 0.12, "s")):
            means = np.asarray([lookup[(model, split)][f"{field}_mean"] for model in models])
            intervals = np.asarray([lookup[(model, split)][f"{field}_ci95"] for model in models])
            axis.errorbar(
                x + offset,
                means,
                yerr=np.vstack((means - intervals[:, 0], intervals[:, 1] - means)),
                fmt=marker,
                capsize=3,
                color="#202020" if split == "test" else "#666666",
                markerfacecolor="#202020" if split == "test" else "white",
                label="Held-out" if split == "test" else "OOD",
            )
        axis.axhline(0, color="#888888", linestyle="--", linewidth=1)
        axis.set_title(title)
        axis.set_xticks(x, [MODEL_LABELS[model] for model in models])
        if percent:
            axis.yaxis.set_major_formatter(lambda value, _position: f"{value:+.0%}")
    axes[0].legend()
    fig.suptitle("Within-checkpoint improvement over making no inventory edits")
    return _save(fig, path)


def _plot_family(outcomes: list[dict[str, Any]], path: Path) -> Path:
    families = sorted({row["family"] for row in outcomes})
    models = ("no_edit", "progress_heuristic", "progress_ranker")
    fig, axes = plt.subplots(2, 1, figsize=(11.8, 5.8), constrained_layout=True)
    image = None
    for axis, split in zip(axes, ("test", "ood"), strict=True):
        matrix = np.asarray([
            [
                np.mean([
                    row["reached_next_rest_rate"]
                    for row in outcomes
                    if row["model"] == model and row["split"] == split and row["family"] == family
                ])
                for family in families
            ]
            for model in models
        ])
        image = axis.imshow(matrix, vmin=0, vmax=1, aspect="auto", cmap="RdYlGn")
        axis.set_title(f"{'Held-out' if split == 'test' else 'OOD'} next-rest success by state family")
        axis.set_xticks(range(len(families)), families, rotation=25, ha="right")
        axis.set_yticks(range(len(models)), [MODEL_LABELS[model].replace("\n", " ") for model in models])
        axis.grid(False)
        for row_index in range(len(models)):
            for column_index in range(len(families)):
                value = matrix[row_index, column_index]
                axis.text(column_index, row_index, f"{value:.0%}", ha="center", va="center")
    assert image is not None
    fig.colorbar(image, ax=axes, label="Reached next rest", shrink=0.8)
    return _save(fig, path, constrained=True)


def _plot_calibration(outcomes: list[dict[str, Any]], path: Path) -> Path:
    rows = [row for row in outcomes if row["model"] == "progress_ranker"]
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.5))
    for split, marker in (("test", "o"), ("ood", "s")):
        selected = [row for row in rows if row["split"] == split]
        predicted = np.asarray([row["predicted_next_rest"] for row in selected])
        observed = np.asarray([row["reached_next_rest_rate"] for row in selected])
        bins = np.minimum((predicted * 10).astype(int), 9)
        bin_rows = [
            (predicted[bins == index].mean(), observed[bins == index].mean(), int((bins == index).sum()))
            for index in range(10)
            if np.any(bins == index)
        ]
        axes[0].plot(
            [item[0] for item in bin_rows],
            [item[1] for item in bin_rows],
            marker=marker,
            linewidth=1.5,
            label="Held-out" if split == "test" else "OOD",
        )
        axes[0].scatter(
            [item[0] for item in bin_rows],
            [item[1] for item in bin_rows],
            s=[20 + 2 * item[2] for item in bin_rows],
            marker=marker,
            alpha=0.55,
        )
        axes[1].scatter(
            [row["predicted_rest_rooms"] for row in selected],
            [row["mean_rest_rooms"] for row in selected],
            marker=marker,
            alpha=0.65,
        )
    axes[0].plot((0, 1), (0, 1), "--", color="#888888")
    axes[0].set(xlabel="Predicted next-rest probability", ylabel="Observed branch rate", xlim=(0, 1), ylim=(0, 1))
    axes[0].set_title("Next-rest reliability (10 equal-width bins)")
    axes[0].legend()
    limit = max(
        3.0,
        max(row["predicted_rest_rooms"] for row in rows),
        max(row["mean_rest_rooms"] for row in rows),
    )
    axes[1].plot((0, limit), (0, limit), "--", color="#888888")
    axes[1].set(xlabel="Predicted future rest rooms", ylabel="Observed mean", xlim=(0, limit), ylim=(0, limit))
    axes[1].set_title("Depth calibration")
    axes[1].text(
        0.02,
        0.98,
        "Each point is one held-out rest state",
        transform=axes[1].transAxes,
        va="top",
        color="#555555",
    )
    fig.suptitle("Learned ranker calibration")
    return _save(fig, path)


def _plot_decisions(outcomes: list[dict[str, Any]], path: Path) -> Path:
    models = ("no_edit", "progress_heuristic", "progress_ranker")
    fig, axes = plt.subplots(1, 4, figsize=(14.8, 4.4))
    specs = (
        ("death_rate", "Death probability", True),
        ("mean_hp_fraction", "HP retained", True),
        ("mean_gold_delta", "Future gold delta", False),
        ("purchase_cost", "Gold spent now", False),
    )
    x = np.arange(len(models), dtype=float)
    width = 0.34
    for axis, (field, title, percent) in zip(axes, specs, strict=True):
        for split_index, split in enumerate(("test", "ood")):
            values = [
                np.mean([row[field] for row in outcomes if row["model"] == model and row["split"] == split])
                for model in models
            ]
            axis.bar(
                x + (split_index - 0.5) * width,
                values,
                width,
                color="#333333" if split == "test" else "white",
                edgecolor="#333333",
                label="Held-out" if split == "test" else "OOD",
            )
        axis.set_title(title)
        axis.set_xticks(x, [MODEL_LABELS[model] for model in models])
        if percent:
            axis.yaxis.set_major_formatter(lambda value, _position: f"{value:.0%}")
    axes[0].legend()
    fig.suptitle("Risk, retained resources, and decision cost")
    return _save(fig, path)


def _plot_training(training: list[dict[str, Any]], path: Path) -> Path:
    fig, axis = plt.subplots(figsize=(8.5, 4.8))
    for (seed, member) in sorted({(row["seed"], row["ensemble_member"]) for row in training}):
        rows = [
            row for row in training
            if row["seed"] == seed and row["ensemble_member"] == member
        ]
        rows.sort(key=lambda row: row["epoch"])
        axis.plot(
            [row["epoch"] for row in rows],
            [row["loss"] for row in rows],
            alpha=0.65,
            label=f"seed {seed}, member {member}",
        )
    axis.set_title("Progress-ranker training loss")
    axis.set_xlabel("Epoch")
    axis.set_ylabel("Multi-outcome loss")
    if len(training) <= 60:
        axis.legend(ncol=2, fontsize=7)
    return _save(fig, path)


def _save(fig: plt.Figure, path: Path, *, constrained: bool = False) -> Path:
    if not constrained:
        fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def _write_index(path: Path, figures: list[Path]) -> None:
    descriptions = {
        "downstream_progress.png": "Future rest-room progress, next-rest survival, and death—not local combat output.",
        "paired_progress_uplift.png": "Within-checkpoint improvement over the no-edit baseline with bootstrap intervals.",
        "progress_by_rest_state.png": "Next-rest success broken down by inventory/run-state family.",
        "ranker_calibration.png": "Predicted probabilities and future depth against observed checkpoint branches.",
        "risk_resources_and_cost.png": "Safety, retained HP/gold, and immediate purchase cost.",
        "ranker_training.png": "Multi-outcome return-ranker optimization curves.",
    }
    lines = [
        "# Rest-room optimizer plots",
        "",
        "> These plots come from the labelled surrogate pipeline run. Replace the branch",
        "> records with real player-agent checkpoint branches before drawing gameplay conclusions.",
        "",
    ]
    for figure in figures:
        lines.extend((
            f"## {figure.stem.replace('_', ' ').title()}",
            "",
            descriptions[figure.name],
            "",
            f"![{figure.stem}]({figure.name})",
            "",
        ))
    path.write_text("\n".join(lines), encoding="utf-8")
