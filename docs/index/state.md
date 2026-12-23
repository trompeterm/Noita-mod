# State: what the agent sees

Sutton: \(S_t\) must be Markov for \(v_\pi(s)\) to be well-defined as a function of \(s\). Pixels, RAM, rays, and entity lists are different feature maps of the same physics.

**Here.** Structured packet, not RGB. `sensor_vector`: body (hp, wallet gold, fly remaining, air remaining, velocities, `x/512`, `y/512`, on_ground, mana, workshop, depth, `shop_legal`, …), padded enemy slots (dx, dy, hp, kind), gold slots, two 16-ray fans (distance + material class), 13×13 `material_patch`. Mines `depth` is 0 for `y < 0` and `1 + floor(y / 512)` underground; skills still `floor(y / 512)`. `biome_id` is the first `EditorModel.biome_keys` match on `BiomeMapGetName` (0 if none). Loadout is applied in Lua (`LIGHT_BULLET`). Editor paints 8 material classes on 32×20 for skills. Mines fills the same 13×13 from live `RaytraceSurfaces` (air / rock / liquid at 16 px), not editor tiles. `CombatEncoder` reads the patch as a 2D conv, not a flat body MLP.

## Digital / complete-enough state vs pixels

### RAM-byte dynamics (Claws)

Source: [Cloning Atari Worlds](https://arxiv.org/abs/2612.13841) (2026).

**Is.** A net that predicts emulator RAM bytes and re-commits each byte each step cloned 26 Atari games exactly on 93% of held-out episodes. Pixel/continuous latents drifted. Agents trained in the clone transferred. First errors sat on uncovered interactions, not horizon.

**Works when.** The underlying state is discrete and fully observed (RAM, registers, packet fields). Regeneration every step stops drift. Does not apply to a loss that scores RGB.

**Sutton.** The environment’s state, not a rendering of it. Dyna (ch. 8) on a model that snaps to the true discrete state.

### Cellular automata

Source: [Why Do Conventional World Models Fail to Learn Cellular Automata?](https://arxiv.org/abs/2609.39604) (2026).

**Is.** CNN / transformer / diffusion world models on Life and unseen CA rules: high pixel accuracy, almost no correct rollouts. Failures named: spatial locality (raster tokens hide neighbors), temporal locality (cell and next state a frame apart), temporal stability (joint denoising). Fixes they isolate: 2D positions, bind cell to previous neighborhood, commit a frame before using it.

**Works when.** Next-state is a local function of discrete cell class (falling sand, Life, Noita materials). Scoring a terrain encoder on pixel loss does not test that.

**Sutton.** If material class is in the real \(S\) and not in the observation, the process is partially observed.

## Egocentric compact maps

### Tile map from memory (Mario)

Source: [Reservoir computing plays Super Mario World](https://arxiv.org/abs/2612.21265) (2026).

**Is.** 16×20 then 22×24 tiles *centred on Mario*, from WRAM, plus scalars, enough to finish a real SNES level. No pixels. Taller view moved the number more than fancier memory. Did not transfer to held-out levels (pool size: [curriculum.md](curriculum.md)).

**Works when.** A cheap local class grid exists in game memory; the policy needs geometry (pits, lava, ceiling) that rays may miss. Player-centred, small.

### Player-relative entity tokens (ORBiT / ORCA)

Source: [ORBiT / ORCA](https://arxiv.org/abs/2610.28197) (2026).

**Is.** Absolute \((x,y)\) forces the net to relearn “right of me” at every screen location and breaks under translation. Player-frame (or other task-relevant anchor) + permutation-invariant set encoder lifted Atari HNS past pixel PPO in their experiments and stayed stable under scene shift.

**Works when.** Variable object count, translation-heavy scenes, a decision-relevant anchor. Empty slots as presence flags, not fake objects at the origin.

**Sutton.** Features (ch. 9). Relative coordinates are a feature transform that matches the symmetry of the task.

**Here.** `Target.dx/dy` is already player-relative. Padded slots, MLP over max-pooled entities, not a transformer.

## Two streams: local spatial + objects

### StreamST-WM

Source: [StreamST-WM](https://arxiv.org/abs/2612.20875) (2026).

**Is.** Holistic frame vectors lose objects under occlusion. Slot models on coarse ViT patches keep objects and blur boundaries. Split: high-res local spatial for geometry, compact relational tokens for objects.

**Works when.** Both terrain and named entities matter. One CNN over a screenshot is the thing they measured against.

### UECD (grid sample at entities)

Source: IEEE CoG 2026, [DOI](https://doi.org/10.1109/cog67430.2026.11778701), [code](https://github.com/mathisdelsart/microrts-drl-uecd).

**Is.** MicroRTS: U-Net over the map plus transformer over unit tokens. Each token concatenates unit attrs, `F.grid_sample` of CNN features at the unit’s cell, and coordinates. Spatial-only blurred units; entity-only lost terrain.

**Works when.** Both a grid and a token list exist. Fusion operator is sample-at-entity, not flatten-and-concat only.

## Discrete vocabularies (ids, not anonymous floats)

### AlphaDefect / SpireNet (STS2)

Source: [AlphaDefect](https://arxiv.org/abs/2611.31076), [SpireNet](https://arxiv.org/abs/2612.14299) (2026).

**Is.** Embed card/relic/enemy *ids* plus rows from the game’s data tables (and engine-computed numbers). Same net with identities stripped: zero wins in AlphaDefect’s report. SpireNet: one token per entity, score a variable action list against those tokens.

**Works when.** The rules depend on named content (spells, materials, enemy kinds). One-hot of an unbounded id list does not scale; a frozen or learned embedding over a vocabulary does. Engine numbers (hp, mana, damage) stay scalars.

**Here.** `EditorModel.entities` / `materials` are tables. Spell id in loadout. `sensor_vector` does not currently carry a spell-id embedding.

## Workshop vs in-world

Source: [HiSTEVE 1.0](https://arxiv.org/abs/2610.31162) (2026).

**Is.** Minecraft GUI and in-world control share a mouse and mean different things. Joint training transferred negatively. Separate RMSNorm branches and separate mouse embeddings stopped that.

**Works when.** The same numeric action has two semantics (inventory click vs fire). Two observation layouts.

**Here.** Combat vs workshop heads and a workshop value net. `in_workshop` on the packet.

## Dense terrain reads

Source: Noita Entangled Worlds `world_ffi` / `ChunkMap`, [IntQuant/noita_entangled_worlds](https://github.com/IntQuant/noita_entangled_worlds).

**Is.** Lua API has no cheap dense material grid. Entangled Worlds reads material ids from live `ChunkMap` (512×512 chunks of 512×512 cells) via LuaJIT FFI.

**Works when.** You need class identity on a neighborhood, not a hit distance. `RaytraceSurfaces` does not yield a 24-class crop at 4 px. Unrestricted Lua is the same privilege the file channel already uses.

**Here.** Rays + material on hit. Mines 13×13 occupancy is `RaytraceSurfaces` / `RaytraceSurfacesAndLiquiform`, not FFI `ChunkMap`.

## Memory / frame stack

Source: Mnih 2015 (stack 4 frames); Machado 2018; Cobbe Procgen (they skipped stacking, “minimally impacts” on that benchmark); Sutton POMDP remark.

**Is.** A finite stack is a finite history feature. An RNN/SSM is a learned history. Neither is Markov if the needed fact is older than the window / hidden capacity.

**Works when.** Flicker, velocity-from-pixels, short aliases. Packet that already includes `vx, vy` does not need a frame stack for velocity.

## Situation table

| Observation problem | Techniques shown on it |
| --- | --- |
| Discrete underlying state | packet / RAM / cell class; snap-back models (Claws) |
| Local CA / sand | discrete class + 2D neighborhood, not RGB loss |
| Geometry around the body | egocentric tile crop from memory |
| Variable objects | player-relative tokens; set encoder when N grows |
| Terrain + units | two streams; sample grid at entity |
| Named content | id embeddings + table columns |
| GUI vs world | split obs and heads |
| Partial observability | include the field, stack, or recurrent + aux readout |
