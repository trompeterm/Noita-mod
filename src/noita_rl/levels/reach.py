from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from noita_rl.levels.catalog import load_catalog

if TYPE_CHECKING:
    from noita_rl.levels.catalog import Catalog
    from noita_rl.levels.level import Level

RISE = 11
SIGHT = 20


@dataclass
class Reach:
    ok: bool
    unmet: list[str] = field(default_factory=list)
    goal_steps: int | None = None
    reachable_cells: int = 0
    max_rise: int = 0
    unreachable_gold: int = 0
    unreachable_enemies: int = 0
    reached: list[tuple[int, int]] = field(default_factory=list, repr=False)

    def features(self) -> dict[str, float]:
        return {
            "goal_steps": float(self.goal_steps or 0),
            "reachable_cells": float(self.reachable_cells),
        }


def _grid(
    level: "Level", catalog: "Catalog"
) -> tuple[list[list[bool]], list[list[bool]], list[list[bool]]]:
    kinds = {m: catalog.kind(m) for m in level.palette}
    hazard = {m: catalog.is_hazard(m) for m in level.palette}
    passable, block, swim = [], [], []
    for r in range(level.rows):
        prow, brow, srow = [], [], []
        for c in range(level.cols):
            m = level.palette[level.tiles[r * level.cols + c]]
            kind = kinds[m]
            ok = not hazard[m] and kind in {"air", "gas", "liquid"}
            prow.append(ok)
            brow.append(kind in {"solid", "powder", "rigid", "unknown"})
            srow.append(kind == "liquid" and not hazard[m])
        passable.append(prow)
        block.append(brow)
        swim.append(srow)
    return passable, block, swim


def _fits(passable: list[list[bool]], cols: int, rows: int, c: int, r: int) -> bool:
    return 0 <= c < cols and 1 <= r < rows and passable[r][c] and passable[r - 1][c]


def _standing(block: list[list[bool]], rows: int, c: int, r: int) -> bool:
    return r + 1 < rows and block[r + 1][c]


def _moves(c: int, r: int, *, standing: bool, swimming: bool) -> list[tuple[int, int, int]]:
    walk = 0 if standing else 1
    climb = 0 if swimming else 2
    moves = []
    for dc in (-1, 1):
        moves.append((c + dc, r, walk))
        moves.append((c + dc, r + 1, 0))
        moves.append((c + dc, r - 1, climb))
    moves.append((c, r + 1, 0))
    moves.append((c, r - 1, climb))
    return moves


def _search(
    level: "Level",
    passable: list[list[bool]],
    block: list[list[bool]],
    swim: list[list[bool]],
    rise: int,
) -> tuple[list[list[int]], list[list[int]], int, list[tuple[int, int]]] | None:
    cols, rows = level.cols, level.rows
    fuel_max = 2 * rise
    sc, sr = level.cell_of(level.spawn[0], level.spawn[1] - 1)
    if not _fits(passable, cols, rows, sc, sr):
        return None
    best = [[-1] * cols for _ in range(rows)]
    dist = [[-1] * cols for _ in range(rows)]
    low = [[rows] * cols for _ in range(rows)]
    start_fuel = fuel_max if _standing(block, rows, sc, sr) else 0
    best[sr][sc], dist[sr][sc], low[sr][sc] = start_fuel, 0, sr
    queue = deque([(sc, sr, start_fuel)])
    max_rise = 0
    while queue:
        c, r, fuel = queue.popleft()
        if fuel < best[r][c]:
            continue
        standing = _standing(block, rows, c, r)
        if standing:
            fuel, base = fuel_max, r
        else:
            base = low[r][c]
        for nc, nr, cost in _moves(c, r, standing=standing, swimming=swim[r][c]):
            if cost > fuel or not _fits(passable, cols, rows, nc, nr):
                continue
            diagonal = nc != c and nr != r
            blocked = not (_fits(passable, cols, rows, nc, r) or _fits(passable, cols, rows, c, nr))
            if diagonal and blocked:
                continue
            left = fuel - cost
            if left > best[nr][nc]:
                best[nr][nc] = left
                if dist[nr][nc] < 0:
                    dist[nr][nc] = dist[r][c] + 1
                low[nr][nc] = base
                max_rise = max(max_rise, base - nr)
                queue.append((nc, nr, left))
    reached = [(c, r) for r in range(rows) for c in range(cols) if best[r][c] >= 0]
    return dist, best, max_rise, reached


def _mark_goal(
    level: "Level", result: Reach, dist: list[list[int]], reached: list[tuple[int, int]]
) -> None:
    hits = [
        dist[r][c]
        for c, r in reached
        if level.in_goal(*level.feet(c, r)) or level.in_goal(*level.center(c, r))
    ]
    if hits:
        result.goal_steps = min(hits)
    else:
        result.unmet.append("reach_goal")


def _gold_blocked(
    level: "Level",
    passable: list[list[bool]],
    covered: set[tuple[int, int]],
    x: float,
    y: float,
) -> bool:
    rows, cols = level.rows, level.cols
    c, r = level.cell_of(x, y - 1)
    if not (0 <= r < rows and 0 <= c < cols and passable[r][c]):
        return True
    return not any(
        (c + dc, r + dr) in covered for dc, dr in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1))
    )


def _enemy_unseen(
    level: "Level",
    passable: list[list[bool]],
    heads: list[tuple[int, int]],
    x: float,
    y: float,
) -> bool:
    ec, er = level.cell_of(x, y - 1)
    return not any(
        abs(hc - ec) + abs(hr - er) <= SIGHT and _clear(passable, hc, hr, ec, er)
        for hc, hr in heads
    )


def check(level: "Level", catalog: "Catalog | None" = None, rise: int | None = None) -> Reach:
    catalog = catalog or load_catalog()
    if rise is None:
        rise = max(1, round(RISE * 8 / level.cell))
    passable, block, swim = _grid(level, catalog)
    found = _search(level, passable, block, swim, rise)
    if found is None:
        return Reach(ok=False, unmet=["spawn"])
    dist, _best, max_rise, reached = found
    result = Reach(ok=True, reachable_cells=len(reached), max_rise=max_rise, reached=reached)
    covered = set()
    for c, r in reached:
        covered.update(((c, r), (c, r - 1)))
    _apply_needs(level, result, (dist, reached, covered), passable)
    result.ok = not result.unmet
    return result


def _apply_needs(
    level: "Level",
    result: Reach,
    found: tuple[list[list[int]], list[tuple[int, int]], set[tuple[int, int]]],
    passable: list[list[bool]],
) -> None:
    dist, reached, covered = found
    for need in level.needs():
        if need == "reach_goal" and level.goal is not None:
            _mark_goal(level, result, dist, reached)
    gold = [e for e in level.entities if e.role == "gold"]
    for e in gold:
        if _gold_blocked(level, passable, covered, e.x, e.y):
            result.unreachable_gold += 1
    if "collect_gold" in level.needs() and result.unreachable_gold:
        result.unmet.append("collect_gold")
    heads = [(c, r - 1) for c, r in reached]
    for e in (e for e in level.entities if e.role == "enemy"):
        if _enemy_unseen(level, passable, heads, e.x, e.y):
            result.unreachable_enemies += 1
    if "kill_all" in level.needs() and result.unreachable_enemies:
        result.unmet.append("kill_all")


def _clear(passable: list[list[bool]], c0: int, r0: int, c1: int, r1: int) -> bool:
    steps = max(abs(c1 - c0), abs(r1 - r0))
    for i in range(1, steps):
        c = round(c0 + (c1 - c0) * i / steps)
        r = round(r0 + (r1 - r0) * i / steps)
        if not passable[r][c]:
            return False
    return True
