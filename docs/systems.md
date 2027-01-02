# Systems record

How the training setup was made faster and checked, with the evidence behind each number. It covers 21 and 22 December 2026. How to run things is in [rosie.md](rosie.md). Learning experiments in the Mines are in [experiments.md](experiments.md).

Every result has an evidence mark:

- **raw**: the output of the job is kept, and the number was read or recomputed from it for this page.
- **text**: the number comes from a pull request, commit message or notes. The raw output was not checked again. "Run kept" means the run folder exists and its settings match the row.

Job numbers are Slurm job IDs. Times in run folder names are an hour ahead of Slurm and git, so match runs by job ID.

## Setup

| Part | Version |
| --- | --- |
| Node | 2 × Intel Xeon Gold 6240 (36 cores, 72 threads), 366 GB memory (two nodes have 734 GB), 4 × Tesla T4 |
| Container | Ubuntu 24.04, Wine 9.0, Python 3.12.3, PyTorch 2.15.0 (CPU), NumPy 1.26.4, Gymnasium 1.4.0 |
| Host | singularity-ce 3.10.0, Slurm |
| Game | Noita `master`, version hash `9dbd52ced019a643169a2db02f46c77f8766c6e5` |
| `noita.exe` SHA-256 | `808d2a0ab51ea0b46e9ad2aeb3327a4b0ce3feae04f32ba26326bf585b5779bd` |

One step is one action of the agent, held for 4 game frames of 1/60 s. In a shop an action runs one frame. Speeds are agent steps per second over all games together. Fast mode uses 35 games per node, one per physical core and one core for the trainer.

## Throughput

The rows use different agents, courses and trainers. Compare only rows that share a group.

| Group | Setting | Games | Steps/s | Jobs | Evidence |
| --- | --- | --- | --- | --- | --- |
| Movement course, PPO, branch `fast-noita` | Normal mode, four T4s | 32 | 278 | | text |
| | Fast mode, one node | 35 | 3,395 and 3,434 | 316357, 316358 | raw, median over updates |
| | Fast mode, four nodes | 140 | 6,200 | 316381 | text, run kept |
| `flat`, REINFORCE, games in step (#5) | Normal mode, four T4s | 30 | 245 | | text |
| | Fast mode | 35 | 340 | | text |
| `skills`, REINFORCE (#7) | Fast mode, games in step | 35 | 255 | | text |
| | Fast mode, independent games | 35 | 2,280 | 316576 | text, run kept |
| | Four T4s, games in step | 30 | 200 | | text |
| | Four T4s, independent games | 30 | 420 | 316578 | text, run kept |
| `flat`, REINFORCE (#7) | Fast mode, independent games | 35 | 2,130 | 316577 | text, run kept |
| `skills`, REINFORCE (#10) | Full game state sent to the trainer | 35 | 1,916 and 1,938 | 316612, 316614 | text, runs kept |
| | Game state removed first | 35 | 2,173 and 2,110 | 316613, 316615 | text, runs kept |
| `skills`, random actions, no trainer | Fast mode | 35 | 3,799 | 316574 | raw, one run |

On `fast-noita`, one million steps took 322 s on one node (316307) and 187 s on four nodes (316381), both measured from the start of the run to its last episode. The run on one node was before the background task fix described below, which costs 2–4%. Four nodes help less than four times because all games wait during a PPO update.

### Fast mode

The policy reads game state and never the picture, so fast mode leaves out drawing and the wait for real time. It changes a private copy of `noita.exe`. Noita's own physics still runs, 1/60 s per frame. [rosie.md](rosie.md#fast-mode) lists the patches with addresses. These were the main problems on the way:

- **Memory leak.** Skipping the draw call also skipped emptying the lists of things to draw. They grew by 11 KB per frame and the game crashed at about 46,000 frames. The patch still empties the lists. (text)
- **Background tasks.** Some tasks in Noita's thread pool are not waited for. At this speed they still ran while the next frame started, and memory was overwritten. Running them on the main thread took crashes from 14 in 118,000 frames to about none, and costs 2–4% speed. (text, commit `8d01d05`)
- **Light.** The player code reads the light map, so light is still computed.

A run of 6,002,816 steps on the movement course finished without an episode ending in `crash` (316349, raw).

**Does fast mode change the game?** The checks so far:

- On the ten movement rooms, a scripted player finished with the same frame counts and returns as in the normal game. In the six rooms without liquid every sensor value was the same. (text)
- On `lava`, the player ended up 0.1–0.2 px to the side in 2 of 4 fast runs and in none of 5 normal runs. (text, #5)
- In Noita's real world, 266 pairs of scripted attempts survived 1,671 and 1,628 steps on average (p = 0.32). A difference of about 3% is not ruled out. The notes call the two sides only "old" and "new", so check what was compared before citing this. (text)
- Burning cells use random numbers in another order than in the normal game.

No trained agent has been compared between fast and normal mode.

### Independent games

Before #7 all games stepped together, so each step took as long as the slowest game and a reset held up everyone. In #7 each game got its own process, and the trainer chooses actions for whichever games are ready, in one batch.

Learning was compared over 3 seeds with 11 games per run. Values are mean episode return up to the given step (raw, recomputed):

| Course | Steps | Games in step | Independent games | Jobs |
| --- | --- | --- | --- | --- |
| `flat` | 150,000 | 3.69, 4.39, 4.62 | 5.44, 5.11, 5.24 | 316579, 316581 |
| `skills` | 75,000 | 2.77, 2.40, 2.54 | 2.91, 3.33, 3.12 | 316580, 316583 |
| `skills` | 134,000 | stopped, 2.94, 2.82 | 3.26, 3.65, 3.67 | 316580, 316583 |

**Correction to #7.** It says both `skills` groups ran for about 150,000 steps. The runs with games in step ended early: seed 1 at 75,020 steps, from the bug fixed in #8, and seeds 2 and 3 near 135,000. The new loop is still ahead at equal length.

### PPO trainer

With PPO in the Mines and 35 fast games, the trainer process was at 100% CPU. In a profile, 55% of its time went to choosing actions, 27% to updates, 9% to receiving steps, 4% to `trace.csv`, 4% to sending and 0.8% to waiting (raw, 316667). #14 removed work that did not affect the result, such as encoding empty enemy slots.

Speed from step 10,000 to 35,000, both versions in turn in the same job (raw, 316691 and 316703):

| | Before | After | Change |
| --- | --- | --- | --- |
| Mines | 796, 832 | 1,032, 975 | +23% |
| `flat` | 902, 853, 912 | 1,161, 1,176, 1,135 | +30% |
| `skills` | 859, 874 | 1,145, 1,153 | +33% |

Given the same made-up observations and seed, actions, metrics and weights were identical after two updates of about 4,480 steps (raw, `eq.out`).

With replayed actions and no updates, the limit was 1,711 steps/s in the Mines and 1,427 on `flat` (raw, 316675, medians of 3). The trainer is still the limit, not the games.

### Runs per node

Fast Mines runs of 16 games that continue from a trained memory agent, 32,000 moves each, whole nodes, every setup once in each of two jobs with the nodes swapped (raw, 318203 and 318204):

| Code | Runs per node | Steps/s per node | Steps/s per run |
| --- | --- | --- | --- |
| Before | 2 | 445, 443 | 222 |
| Before | 5 | 678, 690 | 137 |
| After | 5 | 811, 871 | 168 |
| After | 6 | 869, 846 | 143 |

"After" checks a packet's number before it reads the rest, which the trainer's games did about 32 times per move, and gives a PPO update 4 threads. An update takes 2.2 s instead of 4.0 s. On one thread the new code gives the same weights as the old, bit for bit, and with 4 threads they differ by rounding. The rows with 6 runs also waited 2 ms instead of 0.5 ms between looks at the packet file, which made no difference with 5 runs (818, 864).

Most of the rest is Noita's own simulation: drawing was about 0.4% of the time in a profile. An update on a T4 takes 2.2 s, the same as 4 threads, so a GPU doesn't help here.

Fast Mines runs with `ppo_mines.toml` and 16 games from a new agent, 48,000 steps each, whole nodes, every setup once in each of two jobs (raw, 318250 and 318251):

| Code | Runs per node | Steps/s per node | Steps/s per run |
| --- | --- | --- | --- |
| Before | 2 | 864, 841 | 426 |
| Before | 5 | 1,500, 1,471 | 297 |
| After | 2 | 1,049, 1,101 | 538 |
| After | 4 | 1,875, 1,827 | 463 |
| After | 5 | 1,789, 1,963 | 375 |

- **Trace.** `trace.csv` was opened and closed for every move, about 56% of the trainer's time in a run with five per node. Rows are now written 256 at a time, and when an episode or the run ends. A run that is killed without warning loses the rows since the last write.
- **Packets.** A game read and checked the whole packet at every look, about 32 times per move. It now looks at the packet's number first.

Trained agents get deeper, where the game is slower, so real runs are slower than this. Four threads for the PPO update made no difference here (1,650 and 1,556, compared to 1,556 and 1,630 with one; 318246 and 318247, before the trace change).

## Live view

`scripts/watch_swarm.py` (#11) shows all agents of a run on one map, live or as a replay. It reads `trace.csv`, which has one row per agent and move, from a local folder or over ssh. It shows where agents spend time, where attempts end and how deep each one got. It does not show the game's picture. For a chosen agent it also draws the ground that agent sees (its 32 by 32 terrain map), from packet v12 on. The trace keeps that map for one move in four, so it can be up to three moves old. It was tested on runs e11 and e15, and by following a copy of e11 that was written a bit at a time. The [README](../README.md#watch-a-run) has the commands.

## Bugs that affected results

### Freezes in Noita's particle cleanup (#13)

Fast games sometimes stopped answering, mostly in the first rooms after a launch.

**Cause.** When there are too many particles, Noita removes random ones: it picks one, swaps it with the last one and shortens the list. It picks with `rand() % (count + 1)`, so it can pick the slot after the last particle. The swap at `0x713dca` then writes a 112-byte particle over whatever comes next in memory. In the freezes that were examined, this was the effect shown when a wand is picked up. Its radius became about 1.1 billion, and the main thread never finished converting cells.

**How it was found.** Frozen games were stopped and inspected, then a hardware watchpoint was set on the overwritten address. In each of 5 freezes there was exactly one write to it, from this swap (raw, 316653).

**Fix.** One byte at `0x713d65`, `40` to `90`, removes the `+ 1`.

| `skills`, random actions, fast mode | Without the fix | With the fix | Jobs |
| --- | --- | --- | --- |
| Launches with seeds not picked for freezing | 7 of 220 froze (329,448 steps) | 0 of 218 (335,604 steps) | 316643, 316655 |
| The same test on later code | not run | 0 of 360 (554,900 steps) | 316665 |
| 36 launches, half of them with three seeds picked because they freeze often | 9 of 36 | 0 of 36 | 316662, 316663 |
| Mines | 0 of 35 (143,546 steps) | 0 of 35 (138,960 steps) | 316662, 316663 |

All rows are raw. Fisher's exact test gives p = 0.015 for the first row and p = 0.002 for the third. The first row is the fair comparison, since the seeds in the third were chosen. With no freeze in 890,504 steps, the 95% upper bound is about 3.4 freezes per million steps, compared to 21 per million measured before.

The fix has no measurable cost: 3,626 and 3,827 steps/s with it, 3,750 and 3,607 without (raw, 316664, 35 games on `skills`).

The fix is only in fast mode. In normal mode, 5 of 42 launches stopped (raw, 316644): one was this freeze, and four were page fault crashes that were not looked into (text).

### Other bugs

| Bug | Effect on data | Fixed in |
| --- | --- | --- |
| Shop actions run one frame, but the environment expected four | Every episode that started in a shop ended after one step with `frame_delta` | #6 |
| A room that was already won when it started was not waited for | Training runs on `skills` stopped | #8 |
| PPO waited for 128 moves from every game and kept the rest | In the Mines, old moves went into later updates. 33,406 moves were left at the end of a 100,000-step run | #12 |
| `agent.horizon` was no longer set | The learning rate stayed at 3e-4 when it should fall to 0 | #12 |
| `Transition.info` held the state after the move | The state stored with each move was one move late | #12 |
| Positions were not logged | `trace.csv` had only a header; `x`, `y`, `hp` and `gold` were empty | #12 |

The four bugs fixed in #12 came in when PPO and the independent games were merged (`c61fcb2`, 22 December). Runs e1 to e17 in [experiments.md](experiments.md) started before that merge. In a comparison over 100,000 steps on one node (316661), the learning rate went from 2.9e-4 to 4.9e-6 and `trace.csv` had 100,000 rows after the fix (raw). The 33,406 is text.

## Learning results

### REINFORCE collapse (#9)

At a learning rate of 1e-3, REINFORCE could reach about 90% success and then fall to 0%. Its entropy fell at the same time. Success rate per seed, 11 fast games, 3 seeds (raw, recomputed):

| | 1e-3 | 3e-4 | Jobs |
| --- | --- | --- | --- |
| `flat`, last 50,000 of 500,000 steps | 47, 81, 78% | 100, 100, 100% | 316597, 316600 |
| `skills`, last 100,000 of 1,000,000, episodes from the start of a normal room | 42, 3, 57% | 57, 49, 57% | 316602, 316603 |
| `skills`, same steps, all episodes | 38, 8, 51% | 49, 44, 50% | 316602, 316603 |

With 3e-4, `flat` stayed at 99–100% from about 200,000 to 1.4 million steps (316606, 3 seeds). On `skills` the clear difference is that seed 2 did not collapse. Seed 3 is about the same with both.

An entropy bonus of 0.05 at 1e-3 was stable on `flat` (316598) and gave 41, 37 and 43% on `skills`, counting episodes from the start of a normal room (316604). A limit on advantage scaling still collapsed in 2 of 3 seeds (316599).

**Correction to #9.** Its `skills` row says 31, 3, 57% and 58, 41, 57%. That row counts only episodes from the start of a normal room, which it does not say. Two values could not be reproduced: the finished runs give 42% where it says 31%, and 49% where it says 41%.

### Mines, three seeds

PPO, `configs/ppo_mines.toml`, 1 million steps per seed, 16 fast games per seed, all three on one node (316666, 36 min 55 s, raw). This ran on commit `b1cf64e`, which has the #12 fixes but not #13 or #14.

| Seed | Deepest `y` in `trace.csv` | Attempts finished | Timeout | Died | Moves above ground (`y` < 0) |
| --- | --- | --- | --- | --- | --- |
| 0 | 207 | 20 | 16 | 4 | 79% |
| 1 | 475 | 23 | 15 | 8 | 42% |
| 2 | 354 | 20 | 15 | 5 | 28% |

Depth 2 starts at `y` = 512, and no seed reached it. Most attempts ran out the 40-minute game clock. Earlier single-seed runs got deeper, up to 984 in e11, but reward and data handling both changed in between, so these runs do not show which change matters.

`y` in `episodes.csv` is where an attempt ended, so it can be smaller than the deepest point (163 for seed 0).

## Repeatability

**In progress.** Nothing in this section is on `main` yet. The work is on branch `repeatable`.

The goal is that the same moves from a fresh launch give the same game. That would allow a video of any past attempt to be made later from its logged moves. At first they did not: in a test with 6 fast copies and one drawn copy, the paths split after 146 or 147 moves (raw, 316690).

Sources found so far:

| Source | Where | How it showed | Change |
| --- | --- | --- | --- |
| Clock | About 200 places that read the time | Copies differed in memory from launch | All clock functions return a made-up clock that always starts at the same time and moves a fixed amount with each read |
| Process ID | Mixed into `srand` at `0xddcaf5`, called from `0x92755c` | 72 launches per job gave 3 different seeds (raw, 316708, 316709, 316712) | Left out of the seed. 72 of 72 launches then matched (raw, 316715) |
| Drawing | Drawing takes random numbers | Drawn copies matched each other but split from fast ones, for example at move 328 (raw, 316711) | Random state and clock are saved and put back around drawing |
| Particle flag | Noita leaves it uninitialized | Outcome changed with folder length and environment size (raw, 316738) | The flag is cleared. 316747 then matched for all of them on lists 8 and 9 over 220 moves (raw) |
| Other leftover memory | Not found yet. Paths split in the falling material code at `0x71fcd8` | List 9 below | Being worked on: clear all newly allocated memory |

### Results by patch version

Outcomes can only be compared within one version of the patch, given here as the start of the MD5 of `exe_patch.py`. A move list is a fixed list of random moves in the Mines. "Rows" is the number of logged states, with the start included. It shows where the attempt ended, by death or at the limit of 4,001. The results are raw; that node 12 was overloaded is from notes.

| Patch | Job | Node | Copies per list | Lists | Same within the job | Rows |
| --- | --- | --- | --- | --- | --- | --- |
| not logged (clock change only) | 316704 | 5 | 6 fast | 7, 8, 9 | 7: 6 of 6. 8 and 9: 4 of 6 | list 7: 4,001 |
| `9570e939` | 316718 | 9 | 6 fast | 7, 8, 9 | 18 of 18 | 3,844 / 4,001 / 4,001 |
| `9570e939` | 316735 | 12, overloaded | 6 fast | 7, 8, 9 | 7 and 8: all. 9: 4 of 6 | 221 (limit in this job) |
| `af357c0f` | 316750 | 9 | 6 fast | 7, 8, 9 | 18 of 18 | 597 / 556 / **907** |
| `af357c0f` | 316751 | 12, overloaded | 6 fast | 7, 8, 9 | 18 of 18 | 597 / 556 / **4,001** |
| `af357c0f` | 316752 | 9 | 2 fast | 10 to 19 | 20 of 20 | 702 to 4,001 |
| `af357c0f` | 316753 | 16 | 1 fast, 2 drawn | 7, 8, 9 | 8: all. 7 and 9: drawn copies split from fast, at moves 568 and 416 | fast: 597 / 556 / **875** |

With the latest version, lists 7 and 8 gave the same fast game in all three jobs. List 9 gave a different game in each, although the copies inside a job agreed. A test inside one job is therefore not enough, and the final test has to compare jobs, nodes and folder lengths.

Two early ideas were wrong. Fixing 11 calls to the clock and one `srand` left the split at move 146 (raw, 316696), because most clock reads were elsewhere. Timing between threads was also suspected, but the differences came from seeds and memory.

Old runs cannot be replayed exactly. They used games that were not repeatable, and `trace.csv` does not log `aim_r` or the shop choice.

## Tried and left out

| Idea | Result |
| --- | --- |
| Pinning games to cores with all games in step | Slower: one slow game holds up all (text) |
| Drawing only now and then | The game crashed (text) |
| 8 threads for PPO updates | No clear gain: medians of 1,086 and 1,173 steps/s in the Mines, compared to 1,144 and 1,134 without (raw, 316685, 316687). Weights shift by about 4e-7 (text) |
| One noise draw for all action heads | No gain by itself: 1,104 steps/s in the Mines and 867 on `flat`, compared to 1,134 and 924 (raw, 316687) |

## Limits

- Most speeds have one to three repeats, and some have one. Nodes were shared with other users unless a job took the whole node.
- Rows marked text have not been checked again.
- The Mines result has three seeds and one setting.
- Fast mode has not been compared with normal mode using a trained agent.
- The patches work only on the `noita.exe` above.

## Where the evidence is

| What | Where on Rosie |
| --- | --- |
| Runs | `/data/ai_club/noita-rl/runs/<user>/`, folder names end in the job ID |
| Throughput, learning checks, first repeatability tests | `~koskea/noita/leak/` |
| Freeze search | `~koskea/noita/d-freeze-scripts/` |
| PPO trainer | `~koskea/noita/d-trainer-scripts/` |
| Repeatability | `~koskea/noita/d-repeat-scripts/` |

`docnum.py` and `eqlen.py` in `leak/` recompute the learning tables, `sk.py` gives the `skills` row for normal rooms, and `minesdepth.py` gives the Mines depths.

| Change | Merge commit |
| --- | --- |
| #5 fast mode | `bb052a2` |
| #6 shop steps | `5284995` |
| #7 independent games | `c4059d1` |
| #8 room start | `36a5163` |
| #9 learning rate | `0a5da2b` |
| #10 leaner steps | `c586983` |
| #11 live view | `0bef069` |
| #12 PPO with independent games | `9ca081b` |
| #13 freezes | `b55c979` |
| #14 PPO trainer | `2137c08` |
