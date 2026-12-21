"""Levels cut from Noita's own biome generation: the hardest curriculum levels.

Noita builds a biome such as the Mines (coalmine) from a wang tile template
(data/wang_tiles/coalmine.png) with Sean Barrett's herringbone wang tile algorithm
(stb_herringbone_wang_tile.h, public domain): a template holds hand-drawn 2n x n and
n x 2n tiles whose corners carry colours, and a map is laid out in a herringbone pattern
with each tile's corners matching its neighbours'. One template pixel is a 10 x 10 pixel
block of the world. A pixel's colour is a material (materials.xml wang_color), the biome's
rock (white, which the biome's <Materials> noise turns into soil, sand, coal and wet
rock), air (black), or a spawn point (data/scripts/wang_scripts.csv and the biome's
RegisterSpawnFunction calls): small and big enemies from the biome's spawn tables.

make_area() does the same at the level's scale (cell = 10 px, one template pixel per
cell) and picks a spawn near the top and a goal deep below it that the player can reach,
so the level is a piece of the real Mines to descend through. The templates are read
from the game's data.wak at run time (NOITA_DIR, or the default install); they are not
part of this repository. Not reproduced yet: pixel scenes (structures, oil tanks, the
altar...), items, lamps and props, Noita's biome-edge noise and the "extra layers".
"""

from __future__ import annotations

import io
import math
import os
import random
import re
import warnings
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

from noita_rl.levels.catalog import Catalog, Wak, load_catalog
from noita_rl.levels.level import Entity, Level

CELL = 10  # world pixels per template pixel
AIR, ROCK = 0x000000, 0xFFFFFF
DEFAULT_GAME_DIRS = ("C:/Program Files (x86)/Steam/steamapps/common/Noita",
                     "/mnt/c/Program Files (x86)/Steam/steamapps/common/Noita")
ENEMY_SPAWNS = {"spawn_small_enemies": "small_enemies", "spawn_big_enemies": "big_enemies"}


# ----- herringbone wang tiles (port of stb_herringbone_wang_tile.h, corner and edge types) --------


@dataclass
class Tile:
    constraints: tuple[int, int, int, int, int, int]  # a..f, as in stbhw_tile
    pixels: np.ndarray  # rows x cols of 0xRRGGBB


@dataclass
class Tileset:
    is_corner: bool
    num_color: list[int]
    short_side: int
    h_tiles: list[Tile] = field(default_factory=list)
    v_tiles: list[Tile] = field(default_factory=list)


def _rgb(image: np.ndarray) -> np.ndarray:
    image = image.astype(np.uint32)
    return (image[..., 0] << 16) | (image[..., 1] << 8) | image[..., 2]


def parse_template(image: np.ndarray) -> Tileset:
    """stbhw_build_tileset_from_image: image is rows x cols x 3 (RGB, uint8)."""
    h, w = image.shape[:2]
    flat = image[0].reshape(-1)
    header = [int(flat[w * 3 - 1 - i]) ^ ((i * 55) & 0xFF) for i in range(9)]
    if header[7] == 0xC0:
        is_corner, num_color = True, header[:4] + [0, 0]
        vary_x, vary_y, side = header[4], header[5], header[6]
    else:
        is_corner, num_color = False, header[:6]
        vary_x, vary_y, side = header[6], header[7], header[8]
    if side == 0 or not (0 <= vary_x <= 64 and 0 <= vary_y <= 64):
        raise ValueError("not a herringbone wang tile template")
    ts = Tileset(is_corner, num_color, side)
    pixels = _rgb(image)
    nc = num_color

    def h_row(ypos, ranges, variants):
        xpos = 0
        for _ in range(variants):
            for f in range(ranges[5][0], ranges[5][1] + 1):
                for e in range(ranges[4][0], ranges[4][1] + 1):
                    for d in range(ranges[3][0], ranges[3][1] + 1):
                        for c in range(ranges[2][0], ranges[2][1] + 1):
                            for b in range(ranges[1][0], ranges[1][1] + 1):
                                for a in range(ranges[0][0], ranges[0][1] + 1):
                                    tile = pixels[ypos + 1:ypos + 1 + side, xpos + 1:xpos + 1 + 2 * side]
                                    ts.h_tiles.append(Tile((a, b, c, d, e, f), tile.copy()))
                                    xpos += 2 * side + 3

    def v_row(ypos, ranges, variants):
        xpos = 0
        for _ in range(variants):
            for f in range(ranges[5][0], ranges[5][1] + 1):
                for e in range(ranges[4][0], ranges[4][1] + 1):
                    for d in range(ranges[3][0], ranges[3][1] + 1):
                        for c in range(ranges[2][0], ranges[2][1] + 1):
                            for b in range(ranges[1][0], ranges[1][1] + 1):
                                for a in range(ranges[0][0], ranges[0][1] + 1):
                                    tile = pixels[ypos + 1:ypos + 1 + 2 * side, xpos + 1:xpos + 1 + side]
                                    ts.v_tiles.append(Tile((a, b, c, d, e, f), tile.copy()))
                                    xpos += side + 3

    ypos = 2
    if is_corner:
        for k in range(nc[2]):
            for j in range(nc[1]):
                for i in range(nc[0]):
                    for _ in range(vary_y):
                        h_row(ypos, [(0, nc[1] - 1), (0, nc[2] - 1), (0, nc[3] - 1), (i, i), (j, j), (k, k)], vary_x)
                        ypos += side + 3
        ypos += 2
        for k in range(nc[3]):
            for j in range(nc[0]):
                for i in range(nc[1]):
                    for _ in range(vary_x):
                        v_row(ypos, [(0, nc[0] - 1), (0, nc[3] - 1), (0, nc[2] - 1), (i, i), (j, j), (k, k)], vary_y)
                        ypos += 2 * side + 3
    else:
        for k in range(nc[3]):
            for j in range(nc[4]):
                for i in range(nc[2]):
                    for _ in range(vary_y):
                        h_row(ypos, [(0, nc[2] - 1), (k, k), (0, nc[1] - 1), (j, j), (0, nc[0] - 1), (i, i)], vary_x)
                        ypos += side + 3
        ypos += 2
        for k in range(nc[3]):
            for j in range(nc[4]):
                for i in range(nc[5]):
                    for _ in range(vary_x):
                        v_row(ypos, [(0, nc[0] - 1), (i, i), (0, nc[1] - 1), (j, j), (0, nc[5] - 1), (k, k)], vary_y)
                        ypos += 2 * side + 3
    if ypos > h:
        raise ValueError("image too small for its template header")
    return ts


def _choose(tiles: list[Tile], cells: list[list[int]], spots, rng: random.Random) -> Tile:
    wanted = [cells[y][x] for y, x in spots]
    matches = [t for t in tiles if all(w < 0 or w == c for w, c in zip(wanted, t.constraints))]
    if not matches:
        raise ValueError("no wang tile matches its neighbours")
    tile = rng.choice(matches)
    for (y, x), c in zip(spots, tile.constraints):
        cells[y][x] = c
    return tile


def generate(ts: Tileset, width: int, height: int, rng: random.Random) -> np.ndarray:
    """stbhw_generate_image: a height x width map of 0xRRGGBB."""
    s = ts.short_side
    out = np.zeros((height, width), dtype=np.uint32)
    xmax, ymax = width // s + 6, height // s + 6

    def draw(tile: Tile, x: int, y: int) -> None:
        th, tw = tile.pixels.shape
        x0, y0 = max(x, 0), max(y, 0)
        x1, y1 = min(x + tw, width), min(y + th, height)
        if x0 < x1 and y0 < y1:
            out[y0:y1, x0:x1] = tile.pixels[y0 - y:y1 - y, x0 - x:x1 - x]

    if ts.is_corner:
        cc = ts.num_color
        c = [[rng.randrange(cc[(i - j + 1) & 3]) for i in range(xmax + 6)] for j in range(ymax + 6)]

        def match(x, y):
            return c[y][x] == c[y + 1][x + 1]

        for j in range(ymax - 3):  # repetition reduction
            for i in range(xmax - 3):
                if all(match(i + a, j + b) for a in (0, 1) for b in (0, 1, 2)):
                    p = ((i + 1) - (j + 1) + 1) & 3
                    if cc[p] > 1:
                        c[j + 1][i + 1] = (c[j + 1][i + 1] + 1 + rng.randrange(cc[p] - 1)) % cc[p]
                if all(match(i + a, j + b) for a in (0, 1, 2) for b in (0, 1)):
                    p = ((i + 2) - (j + 1) + 1) & 3
                    if cc[p] > 1:
                        c[j + 1][i + 2] = (c[j + 1][i + 2] + 1 + rng.randrange(cc[p] - 1)) % cc[p]
        h_spots = lambda i, j: [(j + 2, i + 2), (j + 2, i + 3), (j + 2, i + 4), (j + 3, i + 2), (j + 3, i + 3), (j + 3, i + 4)]  # noqa: E731
        v_spots = lambda i, j: [(j + 2, i + 5), (j + 3, i + 5), (j + 4, i + 5), (j + 2, i + 6), (j + 3, i + 6), (j + 4, i + 6)]  # noqa: E731
        hc = vc = c
    else:
        hc = [[-1] * (xmax + 6) for _ in range(ymax + 6)]
        vc = [[-1] * (xmax + 6) for _ in range(ymax + 6)]
        h_spots = v_spots = None
    ypos, j = -s, -1
    while ypos < height:
        phase = j & 3
        i = 0 if phase == 0 else phase - 4
        while True:
            xpos = i * s
            if xpos >= width:
                break
            if xpos + 2 * s >= 0 and ypos >= 0:
                if ts.is_corner:
                    tile = _choose(ts.h_tiles, hc, h_spots(i, j), rng)
                else:
                    tile = _choose_edge(ts.h_tiles, hc, vc, [("h", j + 2, i + 2), ("h", j + 2, i + 3), ("v", j + 2, i + 2),
                                                              ("v", j + 2, i + 4), ("h", j + 3, i + 2), ("h", j + 3, i + 3)], rng)
                draw(tile, xpos, ypos)
            xpos += 3 * s
            if xpos < width:
                if ts.is_corner:
                    tile = _choose(ts.v_tiles, vc, v_spots(i, j), rng)
                else:
                    tile = _choose_edge(ts.v_tiles, hc, vc, [("h", j + 2, i + 5), ("v", j + 2, i + 5), ("v", j + 2, i + 6),
                                                              ("v", j + 3, i + 5), ("v", j + 3, i + 6), ("h", j + 4, i + 5)], rng)
                draw(tile, xpos, ypos)
            i += 4
        ypos += s
        j += 1
    return out


def _choose_edge(tiles, hc, vc, spots, rng):
    grids = {"h": hc, "v": vc}
    wanted = [grids[g][y][x] for g, y, x in spots]
    matches = [t for t in tiles if all(w < 0 or w == c for w, c in zip(wanted, t.constraints))]
    if not matches:
        raise ValueError("no wang tile matches its neighbours")
    tile = rng.choice(matches)
    for (g, y, x), c in zip(spots, tile.constraints):
        grids[g][y][x] = c
    return tile


# ----- the biome ----------------------------------------------------------------------------------


@dataclass
class Biome:
    name: str
    tileset: Tileset
    materials: dict[int, str]  # colour -> material (wang_color)
    spawns: dict[int, str]  # colour -> spawn function
    rock: list[tuple[str, float, float]]  # biome fill: (material, noise min, noise max), first match wins
    rare: list[tuple[str, float]]  # occasional blobs in the rock: (material, chance per block)
    random_colors: dict[int, list[int]] = field(default_factory=dict)  # RandomColor input -> outputs


def find_game_data(game_dir: str | Path | None = None) -> Path | None:
    """data.wak of a Noita install: game_dir, $NOITA_DIR or the default Steam folder."""
    for candidate in (game_dir, os.environ.get("NOITA_DIR"), *DEFAULT_GAME_DIRS):
        if candidate:
            path = Path(candidate) / "data" / "data.wak"
            if path.is_file():
                return path
    return None


def _color(text: str) -> int:
    return int(text.strip().lower()[-6:], 16)


def biome_from_wak(wak: Wak, name: str, catalog: Catalog) -> Biome:
    from PIL import Image

    xml = wak.text(f"data/biome/{name}.xml") or ""
    template = re.search(r'wang_template_file="([^"]+)"', xml)
    script = re.search(r'lua_script="([^"]+)"', xml)
    if not template:
        raise ValueError(f"{name} is not a wang tile biome")
    image = np.asarray(Image.open(io.BytesIO(wak.read(template.group(1)))).convert("RGB"))
    tileset = parse_template(image)
    materials = {}
    for material, info in catalog.materials.items():
        if info.get("wang_color"):
            materials.setdefault(_color(info["wang_color"]), material)
    spawns = {}
    csv = wak.text("data/scripts/wang_scripts.csv") or ""
    for line in csv.splitlines():
        parts = line.split(",")
        if len(parts) > 1 and not parts[0].startswith("#"):
            spawns[_color(parts[0])] = parts[1].strip()
    lua = wak.text(script.group(1)) if script else ""
    for color, function in re.findall(r'RegisterSpawnFunction\(\s*0x([0-9a-fA-F]+)\s*,\s*"(\w+)"', lua or ""):
        spawns[_color(color)] = function
    rock, rare = [], []
    for block in re.findall(r"<MaterialComponent(.*?)>", xml, re.S):
        attrs = dict(re.findall(r'([\w.]+)="([^"]*)"', block))
        if attrs.get("_enabled", "1") != "1" or "material_name" not in attrs:
            continue
        if attrs.get("is_rare") == "1":
            if float(attrs.get("limit_min_y", 0)) <= 300:  # near the top of a biome, where levels are
                rare.append((attrs["material_name"], float(attrs.get("rare_polka_probability", 0.1))))
        else:
            rock.append((attrs["material_name"], float(attrs["material_min"]), float(attrs["material_max"])))
    random_colors = {_color(m.group(1)): [_color(c) for c in m.group(2).split(",")]
                     for m in re.finditer(r'<RandomColor input_color="(\w+)" output_colors="([\w,]+)"', xml)}
    return Biome(name, tileset, materials, spawns, rock or [("rock_static", 0.0, 9.0)], rare, random_colors)


@lru_cache(maxsize=4)
def load_biome(name: str = "coalmine", game_dir: str | None = None) -> Biome | None:
    """The biome from the installed game, or None (with a warning) without one."""
    path = find_game_data(game_dir)
    if path is None:
        warnings.warn("Noita's data.wak wasn't found (set NOITA_DIR): levels at difficulty 0.9+ "
                      "use generated caves instead of the real biome", stacklevel=2)
        return None
    return biome_from_wak(Wak(path), name, load_catalog())


# ----- areas --------------------------------------------------------------------------------------


def _noise(rows: int, cols: int, rng: random.Random, scale: int = 8) -> np.ndarray:
    """Smooth value noise in 0..1."""
    gy, gx = rows // scale + 2, cols // scale + 2
    grid = np.array([[rng.random() for _ in range(gx)] for _ in range(gy)])
    ys, xs = np.arange(rows) / scale, np.arange(cols) / scale
    y0, x0 = ys.astype(int), xs.astype(int)
    fy, fx = (ys - y0)[:, None], (xs - x0)[None, :]
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    a, b = grid[y0][:, x0], grid[y0][:, x0 + 1]
    c, d = grid[y0 + 1][:, x0], grid[y0 + 1][:, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def terrain(biome: Biome, cols: int, rows: int, rng: random.Random) -> tuple[list[list[str]], list[tuple[int, int, str]]]:
    """Material grid (rows x cols) and spawn points (col, row, function) of a fresh piece of the biome."""
    raw = generate(biome.tileset, cols, rows, rng)
    side = biome.tileset.short_side
    noise = 0.45 + 1.15 * _noise(rows, cols, rng)
    grid: list[list[str | None]] = [[None] * cols for _ in range(rows)]
    spawns = []
    picked: dict[tuple[int, int, int], int] = {}
    for r in range(rows):
        for c in range(cols):
            color = int(raw[r, c])
            if color in biome.random_colors:  # one choice per tile-sized block
                choices = biome.random_colors[color]
                key = (color, c // side, r // side)
                if key not in picked:
                    picked[key] = rng.randrange(len(choices))
                color = choices[picked[key]]
            red, green, blue = color >> 16, (color >> 8) & 0xFF, color & 0xFF
            if color in biome.spawns:
                spawns.append((c, r, biome.spawns[color]))
                grid[r][c] = "air"
            elif color in biome.materials and color not in (AIR, ROCK):
                grid[r][c] = biome.materials[color]
            elif red == green == blue:
                grid[r][c] = "rock" if red >= 0x80 else "air"
    # Unknown colours (template corner marks): take the neighbours' terrain.
    for _ in range(4):
        for r in range(rows):
            for c in range(cols):
                if grid[r][c] is None:
                    near = [grid[y][x] for y, x in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1))
                            if 0 <= y < rows and 0 <= x < cols and grid[y][x] is not None]
                    if near:
                        grid[r][c] = max(set(near), key=near.count)
    blobs = set()
    for material, chance in biome.rare:
        for by in range(0, rows, 8):
            for bx in range(0, cols, 8):
                if rng.random() < chance * 0.5:
                    cy, cx, radius = by + rng.randrange(8), bx + rng.randrange(8), rng.choice((1, 1, 2))
                    for y in range(cy - radius, cy + radius + 1):
                        for x in range(cx - radius, cx + radius + 1):
                            if 0 <= y < rows and 0 <= x < cols:
                                blobs.add((y, x, material))
    rare = {(y, x): m for y, x, m in blobs}
    out = []
    for r in range(rows):
        row = []
        for c in range(cols):
            material = grid[r][c] or "rock"
            if material == "rock":
                material = rare.get((r, c)) or next((m for m, lo, hi in biome.rock if lo <= noise[r, c] <= hi),
                                                    biome.rock[-1][0])
            row.append(material)
        out.append(row)
    return out, spawns


def _pick(table: list[dict], rng: random.Random) -> tuple[str, int]:
    total = sum(e["prob"] for e in table)
    roll, acc = rng.random() * total, 0.0
    for entry in table:
        acc += entry["prob"]
        if roll <= acc:
            return entry["entity"], rng.randint(entry["min"], max(entry["min"], entry["max"]))
    return "", 0


def make_area(task, biome: Biome, catalog: Catalog | None = None, attempts: int = 30) -> Level:
    """A piece of the real biome for a LevelTask at difficulty 0.9..1: spawn near the top,
    goal as deep below as the player can reach; enemies from the biome's spawn tables."""
    from noita_rl.levels.compose import level_name
    from noita_rl.levels.reach import check

    catalog = catalog or load_catalog()
    t = min(1.0, max(0.0, (task.difficulty - 0.9) / 0.1))
    cols, rows = 52 + round(44 * t), 40 + round(32 * t)
    enemy_scale = (0.6 + 0.4 * t) if task.skill in ("evade", "survive", "combat") else (0.25 + 0.75 * t) * max(task.mix, 0.4)
    problems = []
    for attempt in range(attempts):
        rng = random.Random(f"area:{biome.name}:{task.difficulty:.4f}:{task.seed}:{task.skill}:{attempt}")
        grid, spawn_points = terrain(biome, cols, rows, rng)
        for c in range(cols):  # a closed box: leaving it is leaving the level
            grid[0][c] = grid[rows - 1][c] = "rock_static"
        for r in range(rows):
            grid[r][0] = grid[r][cols - 1] = "rock_static"
        palette = sorted({m for row in grid for m in row} | {"air"}, key=lambda m: (m != "air", m))
        index = {m: i for i, m in enumerate(palette)}
        level = Level(level_name(task), cols, rows, CELL, palette=palette,
                      tiles=[index[m] for row in grid for m in row], objective="reach_goal")

        def open_cell(c, r):
            return 0 < r < rows and 0 <= c < cols and catalog.kind(grid[r][c]) in ("air", "gas") \
                and catalog.kind(grid[r - 1][c]) in ("air", "gas")

        def stands(c, r):
            return open_cell(c, r) and r + 1 < rows and catalog.kind(grid[r + 1][c]) in ("solid", "powder", "rigid")

        starts = [(c, r) for r in range(2, rows // 3) for c in range(2, cols - 2) if stands(c, r)]
        if not starts:
            problems.append("no place to start")
            continue
        sc, sr = rng.choice(starts)
        level.spawn = level.center(sc, sr)
        probe = check(level, catalog)
        reached = [(c, r) for c, r in probe.reached if stands(c, r)]
        depth = max((r for _, r in reached), default=sr)
        if depth - sr < rows * (0.35 + 0.25 * t):
            problems.append(f"only {depth - sr} rows to descend")
            continue
        deepest = sorted(reached, key=lambda p: -p[1])[:max(3, len(reached) // 20)]
        gc, gr = rng.choice(deepest)
        level.goal_cells(max(1, gc - 1), gr - 2, min(cols - 2, gc + 1), gr)
        for c, r, function in spawn_points:
            which = ENEMY_SPAWNS.get(function)
            if not which or not (0 < c < cols - 1 and 0 < r < rows - 2):  # not in the closing walls
                continue
            v = r / rows  # how far down the biome (Noita: more enemies deeper)
            chance = (2.1 * v + 0.2) if which == "small_enemies" else (1.75 * v - 0.1)
            if abs(c - sc) + abs(r - sr) < 8 or rng.random() > chance * enemy_scale:
                continue
            path, count = _pick(catalog.spawn_table(biome.name, which), rng)
            if not path or not catalog.has_entity(path):
                continue
            while r + 1 < rows - 1 and catalog.kind(grid[r + 1][c]) in ("air", "gas"):
                r += 1  # stand on the ground
            if catalog.kind(grid[r + 1][c]) == "liquid" or catalog.is_hazard(grid[r + 1][c]):
                continue
            for _ in range(min(count, 3)):
                x, y = level.center(c, r)
                level.entities.append(Entity(path, x + rng.uniform(-3, 3), y, "enemy"))
        if task.skill == "survive":  # hold out in the real Mines: no exit
            level.objective, level.goal = "survive", None
        if task.skill == "collect":
            level.objective, level.require = "collect_gold", ["reach_goal"]
            for c, r in rng.sample(reached, min(len(reached), 3 + round(3 * t))):
                level.entities.append(Entity("data/entities/items/pickup/goldnugget_50.xml", *level.center(c, r), "gold", 50))
        level.compact()
        issue = level.problem()
        reach = check(level, catalog) if issue is None else None
        if issue or not reach.ok:
            problems.append(issue or "unreachable: " + ", ".join(reach.unmet))
            continue
        if level.objective == "survive":
            level.seconds = float(10 + 20 * task.difficulty)
        else:
            level.seconds = float(min(180, 5 * math.ceil((20 + 0.6 * reach.goal_steps * (2 - task.difficulty)) / 5)))
        level.meta.update(skills=sorted({task.skill, "area"}), focus=task.skill, difficulty=task.difficulty,
                          mix=task.mix, natural=1.0, seed=task.seed, built=[f"area:{biome.name}"], source="biome",
                          reach=reach.features(), max_rise=reach.max_rise)
        return level
    raise RuntimeError(f"no {biome.name} area for {task}: {'; '.join(problems[-5:])}")
