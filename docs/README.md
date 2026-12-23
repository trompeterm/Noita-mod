# Docs

Train a shared policy on many Noita rooms. The game waits for every action. Rewards and episode laws stay in the Lua [agents.md](../agents.md) names. Vanilla campaign (biomes, mountains, Kolmi, The Work) is [noita/](noita/README.md). Techniques (what exists, where shown, Sutton) live in [index/](index/README.md). CLI flags are `noita-rl --help`.

## Diátaxis

| Kind | Open |
| --- | --- |
| Tutorial | [rosie.md](rosie.md) Setup (first job on the cluster) |
| How-to | [rosie.md](rosie.md) Run, [rooms.md](rooms.md), [editor.md](editor.md) |
| Explanation | [noita/](noita/README.md) (vanilla path), [index/](index/README.md) (Sutton + methods + reward + …), [agents.md](../agents.md) |
| Runs | [experiments.md](experiments.md) (hypothesis, one variable, `episodes.csv` claim) |
| Systems record | [systems.md](systems.md) (speed, bugs and repeatability, with job IDs) |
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

Default train: `world = mines`. Skills caves (gap, lava, water, enemies, gold) stay for dump and verify. One seed is a debug run. Read `episodes.csv` columns `reason`, `return`, `length`.
