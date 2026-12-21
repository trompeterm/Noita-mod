"""Can the player do what a level asks? A static check on the level's cells.

This is a filter for generated levels, not a physics model: it rejects levels that are
certainly broken (the goal sealed off, gold inside a wall, a lava gap too wide to cross) and
measures how far the player must go. The in-game check (`noita-rl room --check`, scripted
policies in a headless game) and training outcomes remain the real test.

The model, in cells:
* the player is one cell wide and two tall (feet cell and head cell);
* it can be where both cells are passable: air, gas and harmless liquids (swimming);
  solids, powders, rigid bodies and hazards (lava, acid, ...) block or kill;
* standing on something solid refills `fuel` (jump + levitation). Rising one cell costs 2,
  moving sideways without support costs 1, falling is free, and in a liquid rising is free.

Defaults: rise = 11 cells, which covers the movement track's walls (up to 9 cells high,
mostly solved in game by scripted policies) with a little to spare for crossing the top.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from noita_rl.levels.catalog import Catalog, load_catalog
from noita_rl.levels.level import Level

RISE = 11  # cells of height one jump + levitation gains (default)
SIGHT = 20  # cells: how far away an enemy can be shot at (combat)


@dataclass
class Reach:
    ok: bool
    unmet: list[str] = field(default_factory=list)  # needs that can't be done
    goal_steps: int | None = None  # moves (cells) from spawn to the goal, if there is one
    reachable_cells: int = 0
    max_rise: int = 0  # the most cells the player had to rise without landing (on the way)
    unreachable_gold: int = 0
    unreachable_enemies: int = 0
    reached: list[tuple[int, int]] = field(default_factory=list, repr=False)  # (col, row) the body can be at

    def features(self) -> dict[str, float]:
        return {"goal_steps": float(self.goal_steps or 0), "reachable_cells": float(self.reachable_cells)}


def _grid(level: Level, catalog: Catalog) -> tuple[list[list[bool]], list[list[bool]], list[list[bool]]]:
    """passable, blocking (something to stand on), swim per cell."""
    kinds = {m: catalog.kind(m) for m in level.palette}
    hazard = {m: catalog.is_hazard(m) for m in level.palette}
    passable, block, swim = [], [], []
    for r in range(level.rows):
        prow, brow, srow = [], [], []
        for c in range(level.cols):
            m = level.palette[level.tiles[r * level.cols + c]]
            kind = kinds[m]
            ok = not hazard[m] and kind in ("air", "gas", "liquid")
            prow.append(ok)
            brow.append(kind in ("solid", "powder", "rigid", "unknown"))
            srow.append(kind == "liquid" and not hazard[m])
        passable.append(prow)
        block.append(brow)
        swim.append(srow)
    return passable, block, swim


def check(level: Level, catalog: Catalog | None = None, rise: int | None = None) -> Reach:
    """rise: cells the player can gain before landing; default RISE for 8 px cells, the same
    height in pixels for other cell sizes."""
    catalog = catalog or load_catalog()
    if rise is None:
        rise = max(1, round(RISE * 8 / level.cell))
    passable, block, swim = _grid(level, catalog)
    cols, rows = level.cols, level.rows
    fuel_max = 2 * rise

    def fits(c: int, r: int) -> bool:
        return 0 <= c < cols and 1 <= r < rows and passable[r][c] and passable[r - 1][c]

    def standing(c: int, r: int) -> bool:
        return r + 1 < rows and block[r + 1][c]

    sc, sr = level.cell_of(level.spawn[0], level.spawn[1] - 1)
    if not fits(sc, sr):
        return Reach(False, ["spawn"])
    best = [[-1] * cols for _ in range(rows)]
    dist = [[-1] * cols for _ in range(rows)]
    low = [[rows] * cols for _ in range(rows)]  # lowest standing row on the way (for max_rise)
    start_fuel = fuel_max if standing(sc, sr) else 0
    best[sr][sc], dist[sr][sc], low[sr][sc] = start_fuel, 0, sr
    queue = deque([(sc, sr, start_fuel)])
    max_rise = 0
    while queue:
        c, r, fuel = queue.popleft()
        if fuel < best[r][c]:
            continue  # a better visit of this cell is queued
        if standing(c, r):
            fuel, base = fuel_max, r
        else:
            base = low[r][c]
        moves = []
        for dc in (-1, 1):
            moves.append((c + dc, r, 0 if standing(c, r) else 1))  # walk / hover
            moves.append((c + dc, r + 1, 0))  # drift down
            moves.append((c + dc, r - 1, 0 if swim[r][c] else 2))  # rise sideways
        moves.append((c, r + 1, 0))
        moves.append((c, r - 1, 0 if swim[r][c] else 2))
        for nc, nr, cost in moves:
            if cost > fuel or not fits(nc, nr):
                continue
            if nc != c and nr != r and not (fits(nc, r) or fits(c, nr)):
                continue  # no squeezing diagonally between two blocks
            left = fuel - cost
            if left > best[nr][nc]:
                best[nr][nc] = left
                if dist[nr][nc] < 0:
                    dist[nr][nc] = dist[r][c] + 1
                low[nr][nc] = base
                max_rise = max(max_rise, base - nr)
                queue.append((nc, nr, left))

    reached = [(c, r) for r in range(rows) for c in range(cols) if best[r][c] >= 0]
    result = Reach(True, reachable_cells=len(reached), max_rise=max_rise, reached=reached)
    covered = set()  # cells the player's body can touch
    for c, r in reached:
        covered.update(((c, r), (c, r - 1)))

    for need in level.needs():
        if need == "reach_goal" and level.goal is not None:
            hits = [dist[r][c] for c, r in reached
                    if level.in_goal(*level.feet(c, r)) or level.in_goal(*level.center(c, r))]
            if hits:
                result.goal_steps = min(hits)
            else:
                result.unmet.append("reach_goal")
    gold = [e for e in level.entities if e.role == "gold"]
    for e in gold:
        # The nugget must sit in open space the player's body reaches (or touches: one cell).
        c, r = level.cell_of(e.x, e.y - 1)
        if not (0 <= r < rows and 0 <= c < cols and passable[r][c]) or \
                not any((c + dc, r + dr) in covered for dc, dr in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1))):
            result.unreachable_gold += 1
    if "collect_gold" in level.needs() and result.unreachable_gold:
        result.unmet.append("collect_gold")
    heads = [(c, r - 1) for c, r in reached]
    for e in (e for e in level.entities if e.role == "enemy"):
        ec, er = level.cell_of(e.x, e.y - 1)
        if not any(abs(hc - ec) + abs(hr - er) <= SIGHT and _clear(passable, hc, hr, ec, er) for hc, hr in heads):
            result.unreachable_enemies += 1
    if "kill_all" in level.needs() and result.unreachable_enemies:
        result.unmet.append("kill_all")
    result.ok = not result.unmet
    return result


def _clear(passable: list[list[bool]], c0: int, r0: int, c1: int, r1: int) -> bool:
    """Line of sight between two cells (the cells in between are passable)."""
    steps = max(abs(c1 - c0), abs(r1 - r0))
    for i in range(1, steps):
        c = round(c0 + (c1 - c0) * i / steps)
        r = round(r0 + (r1 - r0) * i / steps)
        if not passable[r][c]:
            return False
    return True
