# Unseen-worlds test

These are the scripts behind the test tables in `docs/experiments.md` from n24 on. They ran from `~/noita/night` on Rosie and were not in the repository before.

| File | What it does |
|---|---|
| `study8.py` | The test. Every agent plays the same unseen worlds with sampled actions, and each life becomes one JSON line (deepest point, how it ended, kills, every own bomb, hits taken). `SPARE` switches one cause of damage off, `RULE=map` forces the retreat from own bombs. For agents with experts, `KNOCK=2` switches expert 2 off (its output becomes zero), `ROUTER=shuffled` replaces the router's choices, and each life logs which expert was in control from which move on. |
| `study7m.py` | The same test before experts, with its own copy of the agent's forward pass. The rule tests ran on it. |
| `compare.py` | Each arm against a control with 95% ranges. `--paired` for the same agents under two test settings. |
| `gate.sh` | Runs a script inside the container with its own scratch folder. |
| `main8.sh`, `tunem.sh` | How the rule tests were started on the test worlds and on the tuning worlds. |
| `gate8.sh`, `same8.sbatch` | Job 318709: the old and the new test script on one trained agent. `gate8.sh` is Rosie's `gate.sh` with the n24 runs mounted as `/runs`. The job's output path is written relative here. |
| `study6.py`, `study7.py`, `study7l.py`, `sum7.py`, `final26.py`, `cmp48.py`, `main7.sh` | Older versions, kept because logged results came from them. |

## Running it

On a compute node, with the repository clone at `$REPO` and the agents under `$REPO/output/runs`:

```bash
SINGULARITYENV_WORLDS=96 SINGULARITYENV_FIRST=980000 \
  bash gate.sh $REPO /w/study8.py /w/out/n24-base-s0.jsonl /repo/output/runs/night/n24-base-s0
python compare.py out/n24- base bomb attention
```

One test of 96 worlds starts 12 games (`GAMES`, `study8.py` only) and takes up to 90 minutes. `gate.sh` expects the scripts in `~/noita/night` (mounted as `/w`).

World ranges: 980000 to 980095 for tests so far, 970000 to 970047 for settling settings. 940000 to 940095 are not used by any script on this PC and are kept for the final comparison. 900000, 910000, 950000, 960000 and 990000 upwards were used by other checks.

## Checked against Rosie (Jan 2)

The older scripts are the same as the copies in `~/noita/night` on Rosie, with one exception: Rosie's `gate.sh` reads its packages from a prepared folder (`/w/pydeps`) and the one here installs them on each run. `compare.py --paired` on the rule-test lives from Rosie gives the logged results again: `none` 19.6%, retreat +6.5 points [+1.1, +12.4] (logged as [+0.8, +11.9] from other resamples), blast +2.9 [-2.3, +8.4], fire +7.0 [+1.7, +12.6].

## Checked against the game

`study8.py` was run against the game in the container on one PC (Docker, `GAMES=4`), with untrained agents only:

- A plain agent gives the same 8 lives as under `study7m.py`, in every logged field (worlds 970000 to 970007, 1,600 to 6,100 moves each).
- An agent with four experts that have non-zero weights gives different lives. With `KNOCK=0,1,2,3` it gives the plain agent's lives again.
- `ROUTER=shuffled` runs. With a router that picks evenly, the stand-in changes at about three quarters of the router's own switches, because a draw can land on the expert already in control.

On Rosie (job 318709) the trained agent n24-base seed 0 gives the same 24 lives under `study7m.py` on the n24 code and under `study8.py` on this branch, in every logged field (worlds 970000 to 970023). No agent trained with experts exists yet, so `KNOCK` and `ROUTER` have only run on untrained ones.
