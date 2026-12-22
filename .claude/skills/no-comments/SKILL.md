---
name: no-comments
description: >
  Forbids comments and docstrings in code. Use when writing, editing, reviewing,
  or generating Python, Lua, shell, TOML, XML, or Dockerfiles in this repository,
  or when the user mentions comments, docstrings, or code style.
---

# No comments

No comments or docstrings are acceptable.

Do not add them. Remove them from any file you touch. Names, types, tests, and
`agents.md` carry meaning; comments do not.

## Allowed `#` lines

- Shebang (`#!/usr/bin/env bash`)
- Type-checker and linter pragmas (`# type: ignore[...]`, `# noqa`)
- SLURM directives (`#SBATCH ...`)

Nothing else: no section banners, no inline explanations, no "why" notes, no
TODO comments.

## CLI help

User-facing command help is `help=` on cyclopts or argparse, or argparse
`description=`. It is not a function or module docstring.

## Not this rule

Markdown (README, docs, skills, AGENTS.md) is documentation, not code comments.

Wrappers, dict shapes, silent `except`, and extra files are [no-slop](../no-slop/SKILL.md), not this skill.
