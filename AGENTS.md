# Agent instructions

Game events and entities: [agents.md](agents.md). Read it before changing rooms, scoring, spawns, or the agent packet. Reward amounts stay in the Lua files named there. Vanilla campaign (biomes, holy mountains, Kolmisilmä, The Work): [docs/noita/](docs/noita/README.md).

Skills: [experiment](.claude/skills/experiment/SKILL.md), [rl-index](.claude/skills/rl-index/SKILL.md), [debug-run](.claude/skills/debug-run/SKILL.md), [no-comments](.claude/skills/no-comments/SKILL.md), [no-slop](.claude/skills/no-slop/SKILL.md). Prefer small, complete diffs. Code should read like the domain, stay in thin layers, shrink rather than wrap, and use types instead of dicts and string modes.

Technique catalog (what exists, where it was shown, Sutton reasoning): [docs/index/README.md](docs/index/README.md).

Always-on: `.cursor/rules/no-slop.mdc`. Python files also load `.cursor/rules/python.mdc`. Learner/reward/config edits also load `.cursor/rules/rl-index.mdc`.

## Python

Python 3.12, `uv` never `pip`. No comments or docstrings. No `from __future__ import annotations`. Imports at the top of each module (stdlib, third-party, then `noita_rl`). Type-only imports may use `if TYPE_CHECKING:`.

Pydantic / dataclasses / `StrEnum` for real shapes — not `dict[str, Any]`. `try` only at process, file, and game-binary boundaries. Concrete code until a second implementation exists; inline single-line delegates (`cli.py` cyclopts bindings excepted). `Settings` is pydantic-settings with prefix `NOITA_RL_`; no `os.getenv` at call sites.

```bash
uv sync --dev --extra training
uv run ruff check src && uv run ruff format src
uv run noita-rl dump-obs --self-check
uv run noita-rl verify
```

Manufactured checks (`verify`) vs live game (`dump-obs`): [agents.md](agents.md) § Verification.

## Experiments

Before a training run or a change to scoring, rewards, observations, actions, the learner, or episode rules:

- Name the technique, the situation it was shown in, and the Sutton handle ([docs/index/](docs/index/README.md))
- One-sentence hypothesis and the single variable you change
- Read `episodes.csv` columns `reason`, `return`, `length`
- One seed is a debug run, not a result

## Rosie

Docs map: [docs/README.md](docs/README.md). Cluster: [docs/rosie.md](docs/rosie.md). Runtime paths: `NOITA_GAME_DIR`, `NOITA_WORKDIR`, `NOITA_SHARED`.