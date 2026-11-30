from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from noita_rl.rest.experiment import ExperimentConfig, run_experiment
from noita_rl.rest.plots import generate_plots


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="noita-rest-study")
    parser.add_argument("--profile", choices=("smoke", "pilot"), default="smoke")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--plots-only",
        type=Path,
        metavar="EXPERIMENT_DIR",
        help="regenerate figures from an existing experiment without retraining",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.plots_only is not None:
        figures = generate_plots(args.plots_only)
        print(json.dumps({"figures": [str(path) for path in figures]}, indent=2))
        return 0
    config = ExperimentConfig.smoke() if args.profile == "smoke" else ExperimentConfig()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    output = args.output or Path("artifacts") / "rest_decision_experiments" / f"{args.profile}-{stamp}"
    result = run_experiment(config, output)
    print(json.dumps({"output": str(output), "summary": result["summary"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
