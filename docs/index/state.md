# State: grids, entities, loadout

Noita is a falling-sand cellular automaton plus named entities plus a wand. Pixel world models fail on the first of those. Entity transformers fail if they see absolute coordinates. Spell policies fail if they see anonymous floats instead of spell ids.

We already send a structured packet, not RGB. The open question is how much of the world that packet must name exactly.

## What we already do

`NoitaAgent.sense` writes player-relative enemy and gold slots, goal offset, and two 16-ray fans (solid vs liquiform). `sensor_vector` flattens that. The editor paints eight material classes onto a 32×20 grid (`EditorModel.materials`) but the policy never sees the grid — only ray distances. Loadout is one `LIGHT_BULLET` wand (`noita_rl_apply_loadout`).

## Cellular automata, not RGB

**[Why Do Conventional World Models Fail to Learn Cellular Automata?](https://arxiv.org/abs/2609.39604)**

**What works.** On Game of Life and unseen CA rules, CNN / transformer / diffusion world models get most *pixels* right and almost no *rollouts* right. The failures are spatial locality (raster tokens hide which cells are neighbours), temporal locality (a cell’s situation and its next state sit a frame apart), and temporal stability (joint denoising never settles a frame). Fixes are 2D positions, binding each cell to its previous neighbourhood, and committing a frame before using it — not a bigger backbone.

**Why we care.** Noita cells update from material class and neighbours, same as a CA. RGB mixes lava, blood, and wood into similar oranges. Ray distances already discard class: both fans report “hit at *d*”, not *what*. When a room needs liquids or hazards, the obs has to name material classes (or a small discrete palette), with a local neighbourhood, not a screenshot.

**Take.** Exact discrete cell classes; local 2D neighbourhood; do not score a terrain encoder on pixel loss.

**Leave.** Training a world model on Life. Causal freezing / KV-shift gadgets until we actually predict next cells.

## Structured state vs pixels

**[Cloning Atari Worlds (Claws)](https://arxiv.org/abs/2612.13841)**

**What works.** A dynamics net that predicts *emulator RAM bytes* and re-commits each byte every step clones 26 Atari games exactly on 93% of held-out episodes. Pixel / continuous latents drift. Agents trained in the clone transfer to the real game. First errors sit on uncovered interactions, not on horizon length.

**Why we care.** Our packet is already discrete-ish (scaled ints, enums, slots). That is the right kind of state. Do not add a pixel encoder “for richness.” If we ever learn a forward model, it should predict packet fields (and later cell classes), then snap them — not RGB.

**Take.** Digital, complete-enough state; regeneration every step.

**Leave.** Replacing Noita with a learned simulator. We have the real game under Wine.

## Compact egocentric tiles

**[Reservoir computing plays Super Mario World](https://arxiv.org/abs/2612.21265)**

**What works.** A 16×20 (later 22×24) tile map *centred on Mario*, read from WRAM, plus a few scalars, is enough to finish a real SNES level. Pixels are not used. A taller view helped more than fancier memory. The agent did not transfer to held-out levels — variety of geometry was the missing piece (see [curriculum.md](curriculum.md)).

**Why we care.** Our rooms are already 32×20 of 8 px cells. An egocentric crop of those classes (player at a fixed cell) is the cheap spatial stream when rays are not enough: pits, lava channels, ceiling. Keep it small and player-centred.

**Take.** Local tile grid in player frame; read from game memory, not the framebuffer.

**Leave.** Echo-state reservoirs and DAgger planners as the learner. We train REINFORCE/PPO here.

## Player-relative entity tokens

**[ORBiT / ORCA](https://arxiv.org/abs/2610.28197)**

**What works.** Object-centric RL with *absolute* (x, y) relearns the same “thing is to my right” at every screen location and collapses under translation. Putting every object in the player’s (or another task-relevant anchor’s) frame, then a permutation-invariant transformer, lifts Atari HNS past a pixel PPO baseline and stays stable when the scene shifts. The anchor has to be decision-relevant.

**Why we care.** `Target.dx/dy` is already ORCA. Do not switch to world `(x, y)` to “make it richer.” Empty slots stay a presence flag, not a fake entity at the origin. When entity count grows, a set encoder over variable tokens is the sibling of the current padded slots — not a second absolute MLP.

**Take.** Always player-relative positions and velocities; set encoder when N is variable.

**Leave.** Full ORBiT transformer until slots overflow the MLP.

## Local grid + object tokens, not one or the other

**[StreamST-WM](https://arxiv.org/abs/2612.20875)**

**What works.** Holistic frame vectors are fast and lose objects under occlusion. Slot models on coarse ViT patches keep objects and blur boundaries. The split that works: high-res *local* spatial features for geometry, then compact relational tokens for objects. Perception and dynamics want different inductive biases.

**Why we care.** Noita combat is “what is the ground/lava around me” *and* “where is that slime.” Rays + entity slots are the tiny version of that split. A later spatial stream should sit *beside* the entity tokens, not replace them. Do not fuse everything into one CNN over a screenshot.

**Take.** Two streams: local spatial, relational objects.

**Leave.** SAM masks, pixel-aligned tubes, CEM planning. We are not running a visual JEPA on Rosie CPUs.

## Content tables for materials, entities, spells

**[AlphaDefect](https://arxiv.org/abs/2611.31076)** · **[SpireNet](https://arxiv.org/abs/2612.14299)**

**What works.** STS2 agents that embed card/relic/enemy *ids* plus rows from the game’s own data tables (and engine-computed consequences like modified damage) win; the same net with identities stripped wins *zero* runs (AlphaDefect). SpireNet keeps one token per entity with discrete id + numerics, and scores a variable action list against those tokens. Static tables are not optional flavour — they are the representation.

**Why we care.** `EditorModel.entities` and `EditorModel.materials` are already content tables. Spell ids in `loadout.lua` (`LIGHT_BULLET`, later others) should enter the packet as a vocabulary index plus a few numeric columns (mana cost, type), not as anonymous floats. Do not one-hot a growing spell list in `sensor_vector`. When the loadout has more than one wand, the obs names wand slots and spell ids the same way.

**Take.** Frozen or learned embeddings over discrete vocabularies; copy columns from Lua/XML tables; engine-computed numbers (hp, mana) stay numbers.

**Leave.** Tree search at decision time. 19M-parameter character specialists.

## Workshop vs combat

**[HiSTEVE 1.0](https://arxiv.org/abs/2610.31162)**

**What works.** In Minecraft, GUI (crafting/inventory) and in-world control share a mouse but mean different things. Joint training transfers negatively. Separate RMSNorm branches and separate mouse-move embeddings stop that. Long-horizon planning sits in a harness; the controller stays native keys.

**Why we care.** Holy Mountain / wand editing is a different observation and a different action meaning than flying and firing. Do not extend `MOVEMENT_ACTIONS` with inventory clicks on the same head. A workshop branch is a later named change, with its own obs (spell table, slot layout) and actions.

**Take.** Split GUI/workshop from in-world combat at the policy heads.

**Leave.** VLA, VLM planner, task-completion detector. We are not a foundation-model harness.

## Spatial–entity fusion

**UECD** (IEEE CoG 2026, [DOI](https://doi.org/10.1109/cog67430.2026.11778701), [code](https://github.com/mathisdelsart/microrts-drl-uecd))

**What works.** MicroRTS wins from a U-Net over the map *plus* a transformer over unit tokens. Each token concatenates raw unit attrs, bilinear-sampled CNN features at that unit’s grid position (`F.grid_sample`), and coordinates. Enriched tokens scatter back onto the map at two scales. Spatial-only nets blur units into channels; entity-only nets lose terrain.

**Why we care.** The fusion operator, not the U-Net. When we have both a local material grid and entity tokens, sample the grid at each entity (and at the player) instead of flattening both into one vector. `grid_sample` is the sibling — do not invent a third merge.

**Take.** Bilinear sample of spatial features at entity locations; scatter only if the spatial decoder needs it.

**Leave.** CBAM U-Net, IMPALA-CNN, MicroRTS tournament recipe.

## Direct terrain reads

**Noita Entangled Worlds** (`world_ffi` / `ChunkMap`) — [IntQuant/noita_entangled_worlds](https://github.com/IntQuant/noita_entangled_worlds)

**What works.** The Lua API does not give a cheap dense material grid. Entangled Worlds resolves `get_cell` / `chunk_loaded` from the live `ChunkMap` (512×512 chunks of 512×512 cells) via LuaJIT FFI and reads material ids from the cell pointer. That is how multiplayer syncs pixel terrain at all.

**Why we care.** Rays are an API-legal approximation. A local class grid that matches the CA paper and the Mario tile map needs this path (or an equivalent), because `RaytraceSurfaces` will not give 24 material classes around the player at 4 px. Unrestricted Lua (already required for the file channel) is the same privilege class.

**Take.** FFI `ChunkMap` material ids into a small egocentric buffer, pooled to a discrete palette.

**Leave.** Network RLE, authority, `ewext` native decode. We are not syncing worlds.

## Order of adoption

1. Keep relative slots and rays; add material *identity* on the ray hits (or a few extra hazard rays) before a dense grid.
2. Spell / entity / material vocab embeddings when the loadout or entity table grows.
3. Egocentric class grid via `world_ffi` when a named room (lava, water, collapse) cannot be solved from rays.
4. Set encoder + `grid_sample` fusion only after both streams exist.
5. Workshop branch only when a room requires the Holy Mountain.
