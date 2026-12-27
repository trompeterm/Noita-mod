# Experiment 11 — First Holy Mountain campaign target

Experiment 10 learned a leftward detour in drills but failed to enter the Mines in one full vanilla attempt. The target here is entering the first Holy Mountain alive via a portal. The biome band alone is insufficient: old shared traces entered biome 4 by ordinary downward movement (jobs 316743, 316865, 316884). The rollout harness detects a position discontinuity into biome 4 and records the approach so the portal arrival can be verified.

## Navigation pilot

Compare a hand-designed local path planner with Experiment 08's sampled control PPO checkpoint. The planner uses observed nearby terrain, a visit history and localized portal candidates. It controls movement and fires the primary wand toward close targets when the corresponding terrain ray is clear. It starts with the same vanilla equipment and world seeds 0–2, with normal physics and no relocation or health changes beyond the existing harness. This experiment varies the controller, including its local terrain survey. It does not isolate the policy from the added sensor. Use arrival, maximum y, reason and position traces.

## Forest reward pilot

Dense progress rewards provide credit before reaching a sparse goal. The [reward index](index/reward.md) discusses Sutton's reward hypothesis and the policy-invariance conditions for potential-based shaping. Both arms retain the standard signed depth delta. The treatment adds an eastward potential difference until first Mines entry. At that transition it reaches its ceiling, then stays fixed for the rest of the episode. There is no direction bonus underground.

Hypothesis. Adding forest progress increases the fraction of vanilla episodes entering the Mines without hurting survival or maximum underground depth.

Use a matched seed-0 PPO pilot as a diagnostic and use three matched seeds before generalizing a reward claim. Both arms train from scratch in the vanilla world. Read `reason`, `return` and `length` plus PPO metrics and biome/progress traces. Compare Mines entry and maximum y, and verify any Holy Mountain arrival from a live trajectory.

The navigation pilot runs as job 317791 and the matched Experiment 08 baseline as 317790. Follow-up 317796 uses PPO movement until 12 game seconds without a new depth milestone, then enables the survey planner for about seven game seconds. Follow-up 317795 evaluates the older compatible campaign checkpoint from job 316560.

DGX reported no immediate capacity. The forest-reward pilot uses CPU batch for both arms, 317793 (control) and 317794 (forest shaping), 600,000 training steps each. Both launch three matched vanilla evaluations after training.

## First Holy Mountain reached

| Reset seed | World seed | Survey planner max y | PPO control max y | Survey planner end |
| --- | ---: | ---: | ---: | --- |
| 0 | 1813382119 | 515.3 | 528.5 | Evaluation cap |
| 1 | 288545019 | **1350.9** | 575.4 | **Holy Mountain portal** |
| 2 | 2053067962 | 800.3 | 195.0 | Death |

The survey controller entered the Mines in all three attempts and reached the first Holy Mountain in one. At frame 25,564 (7:06.1), it teleported from the powered portal at (776.0, 1070.0) to (-679.5, 1350.9), biome 4, with 3.54/4 HP and 158 gold. No positions, health, gear, or terrain were manipulated by the controller. The existing environment initialized the standard starting loadout, and the controller used normal game inputs and a local terrain/portal survey. This is success for a planning controller on one world, not evidence that either PPO reward arm has succeeded.

See the [successful trajectory](../output/exp11/navigation-1/trace.csv) and [summarized run](../output/exp11/navigation-1/result.json). The successful run used headless rendering disabled. Job 317798 is a fresh rendered attempt on that seed and records to death or ten game minutes. Job 317797 tests lateral recovery on the same seed.

The additional older checkpoint evaluation failed in job 317795 because the container could not see the checkpoint path. Retry 317799 uses a local copy of the same authorized checkpoint.

## Completed follow-ups

The [rendered vanilla run](../output/exp11/vanilla/full-life.mp4) entered the powered portal at game frame 12,492 (3:28.2), with 1.73/4 HP and 67 gold. It died in the mountain at frame 13,467 (3:44.5). The lateral-recovery variant also arrived on the same seed, after 11:13.9. These repeat one world and do not establish cross-seed reliability. Neither the hybrid nor the older campaign checkpoint entered the mountain on the three tested seeds.

| PPO reward | Mines entry in evaluation | Max y in evaluation | Max y during training | Recorded training deaths / timeouts |
| --- | ---: | ---: | ---: | ---: |
| Depth only | 0/3 | 138.3 | 310.4 | 5 / 7 |
| Depth plus forest progress | 2/3 | 274.3 | 845.3 | 46 / 11 |

Mines entry uses any trace sample in biome 3 or 12. All six final-PPO evaluations hit their eight-minute cap with no portal arrival. Both training jobs ran 600,000 steps with 292 finite PPO updates. The training episode counts differ sharply because the control stayed alive longer and spent more time in long timeouts. The fixed evaluation budget and matched worlds make the entry comparison easier to interpret. This supports the forest-reward hypothesis on the pilot seed. Continue treating navigation beyond the entrance as a separate problem.

### Rendered run review

The controller looped around the same upper Mines pocket for roughly 1:53 of game time (0:36–2:29) before making sustained downward progress. The apparent portal bounce is visible in the raw X11 capture as well as the final encode. After the single position jump at game frame 12492, all 245 remaining telemetry samples place the player in biome 4. Frames that show the original portal still have post-teleport coordinates in the overlay. This points to a camera or rendering issue. The exact cause is unverified.

Inside the mountain, the controller descended into a liquid pool next to the health pickup. The video shows its oxygen meter empty before HP begins steadily dropping. The trace shows no return to the Mines and no HP loss during the teleport itself. Drowning is the most likely cause of death. The navigation survey uses solid-terrain rays for its graph and assigns no additional cost to submerged routes.
