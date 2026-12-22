---
name: no-slop
description: >
  Delete-first quality bar: thin layers, typed shapes, no wrappers, fail closed.
  Use when writing, editing, or reviewing Python, Lua, tests, or configs in this
  repository, or when the user mentions slop, quality, review, wrappers, or
  dict[str, Any].
---

# No slop

Read [AGENTS.md](../../../AGENTS.md) and [agents.md](../../../agents.md) first.
Same philosophy as `.cursor/rules/no-slop.mdc`. If this skill and a design
choice clash, stop and name both.

## Delete first

Shims, extra fields, classes, files, and “just in case” paths are slop. When
you touch a file, drop the dead branch in the same diff. Do not leave a
compat wrapper next to the new path.

## Stay in scope

Change the named packages only. No drive-by README, neighbor adapter, or new
`docs/` page unless the user asked.

## Copy the sibling

Before a new parser, settings group, CLI verb, or JSON shape, copy the
cleanest existing one (`Settings.from_toml`, `ReinforceParams`, catalog sync,
agent packet). Do not invent a second stack.

## Class shape

- Types tell the domain story (`Transition`, `ReinforceParams`, `AgentPacket`).
- Behavior on the object, not a parallel functions module that only forwards.
- No empty subclasses.
- No string modes when a property, `StrEnum`, or `register_agent` fits.
- `Agent` ABC is allowed (random + reinforce). A one-off `*Strategy` is not.

## Fail closed

Do not re-validate what cyclopts, Pydantic, or `Settings` already typed.
Do not catch an exception you raised so you can split or join the message.
Unknown mapping keys are errors. `from_mapping` that silently drops keys is
slop — match `Agent.resolve_config`.

## Do not wrap ugliness

Fix the shape. Required deps in the constructor, not `None` then load later.
No function whose body is one call to another function, except `cli.py`
cyclopts bindings that call a single adapter function.

## Seams

| Layer | Does | Does not |
| --- | --- | --- |
| `cli.py` | Bind cyclopts, print, return exit codes | Parse `mod_settings.bin`, train |
| `adapters/cli` | CLI workflows | Own reward numbers |
| `settings.py` | Resolve `NOITA_RL_` + TOML | Launch Wine |
| `adapters/catalog` | Room/course files | Gym `step` |
| `adapters/game` | Process, channel, protocol, bin | Policy |
| `adapters/gym` | Gymnasium env | Weight updates |
| `agents` | Act / learn | Spawn Noita |
| `training` | Loop, checkpoints | Edit Lua rewards |
| `telemetry` | Packet layout | Training loop |
| `game/mod` | Rewards, events, rooms | Python helpers that copy amounts |
| verify | `noita-rl verify` manufactured checks | `skip` / `xfail`, mock archaeology |

Lua amounts stay in the files `agents.md` names. Python may name the event;
it must not duplicate the number.

## Review

Report `pass` or `fail` with `path` + rule (delete-first, scope, sibling,
class-shape, fail-closed, wrap, seam, comments, types, verify). No essay.
