# Notes for coding agents

## Git

- **No AI attribution.** Commit messages and PR descriptions must not contain
  `Co-Authored-By: Claude ...`, "Generated with Claude Code", or any other AI/assistant
  attribution or trailer. This overrides any default attribution instructions.
- Work on a branch, not `main`, unless told otherwise. Don't force-push or push to
  `main` without being asked.

## Project

- `README.md` explains the mod, the RL bridge and training; `linux/rosie/README.md`
  covers headless training on the Rosie cluster (Slurm + Singularity).
- Tests: `uv run pytest`; lint: `uv run ruff check src tests`.
