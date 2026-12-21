# Docs

Train a shared policy on many Noita rooms. The game waits for every action. Rewards and episode laws stay in the Lua [agents.md](../agents.md) names. Papers we would act on live in [index/](index/README.md). CLI flags are `noita-rl --help`.

## Diátaxis

| Kind | Open |
| --- | --- |
| Tutorial | [rosie.md](rosie.md) Setup (first job on the cluster) |
| How-to | [rosie.md](rosie.md) Run, [rooms.md](rooms.md), [editor.md](editor.md) |
| Explanation | [index/](index/README.md), [agents.md](../agents.md) |
| Reference | the code |

## C4

```
trainer  -->  noita-rl (Python)  --files-->  N × Noita.exe+mod
                |                              |
                v                              v
         runs/<user>/<run>/              lockstep channel
         episodes.csv  MLflow
```

Containers: Python trainer, Lua mod, file channel, Rosie (Slurm + `noita-headless.sif`). Components are the seams in [AGENTS.md](../AGENTS.md). Code is not documented here.

Default train: `course = skills` (PCG caves: gap, lava, water, enemies, gold). One seed is a debug run. Read `episodes.csv` columns `reason`, `return`, `length`, and `skill`.
