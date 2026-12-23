import io
import math
import os
import random
import re
import warnings
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from PIL import Image

from noita_rl.levels.catalog import Catalog, Wak, load_catalog
from noita_rl.levels.level import Entity, Level
from noita_rl.levels.reach import Reach, check
from noita_rl.levels.skills import CODES

if TYPE_CHECKING:
    from noita_rl.levels.compose import LevelTask

CELL = 10
AIR, ROCK = (0, 16777215)
DEFAULT_GAME_DIRS = (
    "C:/Program Files (x86)/Steam/steamapps/common/Noita",
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Noita",
)
ENEMY_SPAWNS = {"spawn_small_enemies": "small_enemies", "spawn_big_enemies": "big_enemies"}
CORNER_MARK = 192
MAX_VARY = 64
HEADER_XOR = 55
HEADER_LEN = 9
ROCK_LUMA = 128
RARE_LIMIT_Y = 300
BLOB_STEP = 8
SPAWN_GAP = 8
MAX_ENEMY_COPIES = 3
GOLD_VALUE = 50
AREA_ATTEMPTS = 30
FILL_PASSES = 4


@dataclass
class Tile:
    constraints: tuple[int, int, int, int, int, int]
    pixels: np.ndarray


@dataclass
class Tileset:
    is_corner: bool
    num_color: list[int]
    short_side: int
    h_tiles: list[Tile] = field(default_factory=list)
    v_tiles: list[Tile] = field(default_factory=list)


def _rgb(image: np.ndarray) -> np.ndarray:
    image = image.astype(np.uint32)
    return image[..., 0] << 16 | image[..., 1] << 8 | image[..., 2]


def _header(image: np.ndarray) -> list[int]:
    w = image.shape[1]
    flat = image[0].reshape(-1)
    return [int(flat[w * 3 - 1 - i]) ^ i * HEADER_XOR & 255 for i in range(HEADER_LEN)]


def _h_row(
    ts: Tileset,
    pixels: np.ndarray,
    ypos: int,
    ranges: list[tuple[int, int]],
    variants: int,
) -> None:
    side = ts.short_side
    xpos = 0
    for _ in range(variants):
        for f in range(ranges[5][0], ranges[5][1] + 1):
            for e in range(ranges[4][0], ranges[4][1] + 1):
                for d in range(ranges[3][0], ranges[3][1] + 1):
                    for c in range(ranges[2][0], ranges[2][1] + 1):
                        for b in range(ranges[1][0], ranges[1][1] + 1):
                            for a in range(ranges[0][0], ranges[0][1] + 1):
                                tile = pixels[
                                    ypos + 1 : ypos + 1 + side, xpos + 1 : xpos + 1 + 2 * side
                                ]
                                ts.h_tiles.append(Tile((a, b, c, d, e, f), tile.copy()))
                                xpos += 2 * side + 3


def _v_row(
    ts: Tileset,
    pixels: np.ndarray,
    ypos: int,
    ranges: list[tuple[int, int]],
    variants: int,
) -> None:
    side = ts.short_side
    xpos = 0
    for _ in range(variants):
        for f in range(ranges[5][0], ranges[5][1] + 1):
            for e in range(ranges[4][0], ranges[4][1] + 1):
                for d in range(ranges[3][0], ranges[3][1] + 1):
                    for c in range(ranges[2][0], ranges[2][1] + 1):
                        for b in range(ranges[1][0], ranges[1][1] + 1):
                            for a in range(ranges[0][0], ranges[0][1] + 1):
                                tile = pixels[
                                    ypos + 1 : ypos + 1 + 2 * side, xpos + 1 : xpos + 1 + side
                                ]
                                ts.v_tiles.append(Tile((a, b, c, d, e, f), tile.copy()))
                                xpos += side + 3


def _corner_tiles(ts: Tileset, pixels: np.ndarray, nc: list[int], vary_x: int, vary_y: int) -> int:
    side = ts.short_side
    ypos = 2
    for k in range(nc[2]):
        for j in range(nc[1]):
            for i in range(nc[0]):
                for _ in range(vary_y):
                    _h_row(
                        ts,
                        pixels,
                        ypos,
                        [
                            (0, nc[1] - 1),
                            (0, nc[2] - 1),
                            (0, nc[3] - 1),
                            (i, i),
                            (j, j),
                            (k, k),
                        ],
                        vary_x,
                    )
                    ypos += side + 3
    ypos += 2
    for k in range(nc[3]):
        for j in range(nc[0]):
            for i in range(nc[1]):
                for _ in range(vary_x):
                    _v_row(
                        ts,
                        pixels,
                        ypos,
                        [
                            (0, nc[0] - 1),
                            (0, nc[3] - 1),
                            (0, nc[2] - 1),
                            (i, i),
                            (j, j),
                            (k, k),
                        ],
                        vary_y,
                    )
                    ypos += 2 * side + 3
    return ypos


def _edge_tiles(ts: Tileset, pixels: np.ndarray, nc: list[int], vary_x: int, vary_y: int) -> int:
    side = ts.short_side
    ypos = 2
    for k in range(nc[3]):
        for j in range(nc[4]):
            for i in range(nc[2]):
                for _ in range(vary_y):
                    _h_row(
                        ts,
                        pixels,
                        ypos,
                        [
                            (0, nc[2] - 1),
                            (k, k),
                            (0, nc[1] - 1),
                            (j, j),
                            (0, nc[0] - 1),
                            (i, i),
                        ],
                        vary_x,
                    )
                    ypos += side + 3
    ypos += 2
    for k in range(nc[3]):
        for j in range(nc[4]):
            for i in range(nc[5]):
                for _ in range(vary_x):
                    _v_row(
                        ts,
                        pixels,
                        ypos,
                        [
                            (0, nc[0] - 1),
                            (i, i),
                            (0, nc[1] - 1),
                            (j, j),
                            (0, nc[5] - 1),
                            (k, k),
                        ],
                        vary_y,
                    )
                    ypos += 2 * side + 3
    return ypos


def parse_template(image: np.ndarray) -> Tileset:
    h = image.shape[0]
    header = _header(image)
    if header[7] == CORNER_MARK:
        is_corner, num_color = True, [*header[:4], 0, 0]
        vary_x, vary_y, side = header[4], header[5], header[6]
    else:
        is_corner, num_color = False, header[:6]
        vary_x, vary_y, side = header[6], header[7], header[8]
    if side == 0 or not (0 <= vary_x <= MAX_VARY and 0 <= vary_y <= MAX_VARY):
        msg = "not a herringbone wang tile template"
        raise ValueError(msg)
    ts = Tileset(is_corner, num_color, side)
    pixels = _rgb(image)
    ypos = (
        _corner_tiles(ts, pixels, num_color, vary_x, vary_y)
        if is_corner
        else _edge_tiles(ts, pixels, num_color, vary_x, vary_y)
    )
    if ypos > h:
        msg = "image too small for its template header"
        raise ValueError(msg)
    return ts


def _choose(
    tiles: list[Tile], cells: list[list[int]], spots: list[tuple[int, int]], rng: random.Random
) -> Tile:
    wanted = [cells[y][x] for y, x in spots]
    matches = [
        t for t in tiles if all(w < 0 or w == c for w, c in zip(wanted, t.constraints, strict=True))
    ]
    if not matches:
        msg = "no wang tile matches its neighbours"
        raise ValueError(msg)
    tile = rng.choice(matches)
    for (y, x), c in zip(spots, tile.constraints, strict=True):
        cells[y][x] = c
    return tile


def _draw(out: np.ndarray, tile: Tile, x: int, y: int) -> None:
    height, width = out.shape
    th, tw = tile.pixels.shape
    x0, y0 = max(x, 0), max(y, 0)
    x1, y1 = min(x + tw, width), min(y + th, height)
    if x0 < x1 and y0 < y1:
        out[y0:y1, x0:x1] = tile.pixels[y0 - y : y1 - y, x0 - x : x1 - x]


def _match(cells: list[list[int]], x: int, y: int) -> bool:
    return cells[y][x] == cells[y + 1][x + 1]


def _jitter_corners(
    cells: list[list[int]], cc: list[int], xmax: int, ymax: int, rng: random.Random
) -> None:
    for j in range(ymax - 3):
        for i in range(xmax - 3):
            if all(_match(cells, i + a, j + b) for a in (0, 1) for b in (0, 1, 2)):
                p = i + 1 - (j + 1) + 1 & 3
                if cc[p] > 1:
                    step = cells[j + 1][i + 1] + 1 + rng.randrange(cc[p] - 1)
                    cells[j + 1][i + 1] = step % cc[p]
            if all(_match(cells, i + a, j + b) for a in (0, 1, 2) for b in (0, 1)):
                p = i + 2 - (j + 1) + 1 & 3
                if cc[p] > 1:
                    step = cells[j + 1][i + 2] + 1 + rng.randrange(cc[p] - 1)
                    cells[j + 1][i + 2] = step % cc[p]


def _h_spots(i: int, j: int) -> list[tuple[int, int]]:
    return [
        (j + 2, i + 2),
        (j + 2, i + 3),
        (j + 2, i + 4),
        (j + 3, i + 2),
        (j + 3, i + 3),
        (j + 3, i + 4),
    ]


def _v_spots(i: int, j: int) -> list[tuple[int, int]]:
    return [
        (j + 2, i + 5),
        (j + 3, i + 5),
        (j + 4, i + 5),
        (j + 2, i + 6),
        (j + 3, i + 6),
        (j + 4, i + 6),
    ]


def _place_h(
    ts: Tileset,
    grids: tuple[list[list[int]], list[list[int]]],
    ij: tuple[int, int],
    rng: random.Random,
) -> Tile:
    hc, vc = grids
    i, j = ij
    if ts.is_corner:
        return _choose(ts.h_tiles, hc, _h_spots(i, j), rng)
    return _choose_edge(
        ts.h_tiles,
        hc,
        vc,
        [
            ("h", j + 2, i + 2),
            ("h", j + 2, i + 3),
            ("v", j + 2, i + 2),
            ("v", j + 2, i + 4),
            ("h", j + 3, i + 2),
            ("h", j + 3, i + 3),
        ],
        rng,
    )


def _place_v(
    ts: Tileset,
    grids: tuple[list[list[int]], list[list[int]]],
    ij: tuple[int, int],
    rng: random.Random,
) -> Tile:
    hc, vc = grids
    i, j = ij
    if ts.is_corner:
        return _choose(ts.v_tiles, vc, _v_spots(i, j), rng)
    return _choose_edge(
        ts.v_tiles,
        hc,
        vc,
        [
            ("h", j + 2, i + 5),
            ("v", j + 2, i + 5),
            ("v", j + 2, i + 6),
            ("v", j + 3, i + 5),
            ("v", j + 3, i + 6),
            ("h", j + 4, i + 5),
        ],
        rng,
    )


def generate(ts: Tileset, width: int, height: int, rng: random.Random) -> np.ndarray:
    s = ts.short_side
    out = np.zeros((height, width), dtype=np.uint32)
    xmax, ymax = width // s + 6, height // s + 6
    if ts.is_corner:
        cc = ts.num_color
        cells = [
            [rng.randrange(cc[i - j + 1 & 3]) for i in range(xmax + 6)] for j in range(ymax + 6)
        ]
        _jitter_corners(cells, cc, xmax, ymax, rng)
        hc = vc = cells
    else:
        hc = [[-1] * (xmax + 6) for _ in range(ymax + 6)]
        vc = [[-1] * (xmax + 6) for _ in range(ymax + 6)]
    ypos, j = -s, -1
    while ypos < height:
        phase = j & 3
        i = 0 if phase == 0 else phase - 4
        while True:
            xpos = i * s
            if xpos >= width:
                break
            if xpos + 2 * s >= 0 and ypos >= 0:
                _draw(out, _place_h(ts, (hc, vc), (i, j), rng), xpos, ypos)
            xpos += 3 * s
            if xpos < width:
                _draw(out, _place_v(ts, (hc, vc), (i, j), rng), xpos, ypos)
            i += 4
        ypos += s
        j += 1
    return out


def _choose_edge(
    tiles: list[Tile],
    hc: list[list[int]],
    vc: list[list[int]],
    spots: list[tuple[str, int, int]],
    rng: random.Random,
) -> Tile:
    grids = {"h": hc, "v": vc}
    wanted = [grids[g][y][x] for g, y, x in spots]
    matches = [
        t for t in tiles if all(w < 0 or w == c for w, c in zip(wanted, t.constraints, strict=True))
    ]
    if not matches:
        msg = "no wang tile matches its neighbours"
        raise ValueError(msg)
    tile = rng.choice(matches)
    for (g, y, x), c in zip(spots, tile.constraints, strict=True):
        grids[g][y][x] = c
    return tile


@dataclass
class Biome:
    name: str
    tileset: Tileset
    materials: dict[int, str]
    spawns: dict[int, str]
    rock: list[tuple[str, float, float]]
    rare: list[tuple[str, float]]
    random_colors: dict[int, list[int]] = field(default_factory=dict)


def find_game_data(game_dir: str | Path | None = None) -> Path | None:
    for candidate in (game_dir, os.environ.get("NOITA_DIR"), *DEFAULT_GAME_DIRS):
        if candidate:
            path = Path(candidate) / "data" / "data.wak"
            if path.is_file():
                return path
    return None


def _color(text: str) -> int:
    return int(text.strip().lower()[-6:], 16)


def _biome_materials(catalog: Catalog) -> dict[int, str]:
    materials = {}
    for material, info in catalog.materials.items():
        if info.get("wang_color"):
            materials.setdefault(_color(info["wang_color"]), material)
    return materials


def _biome_spawns(wak: Wak, lua: str) -> dict[int, str]:
    spawns = {}
    csv = wak.text("data/scripts/wang_scripts.csv") or ""
    for line in csv.splitlines():
        parts = line.split(",")
        if len(parts) > 1 and not parts[0].startswith("#"):
            spawns[_color(parts[0])] = parts[1].strip()
    for color, function in re.findall(
        'RegisterSpawnFunction\\(\\s*0x([0-9a-fA-F]+)\\s*,\\s*"(\\w+)"', lua or ""
    ):
        spawns[_color(color)] = function
    return spawns


def _biome_rocks(xml: str) -> tuple[list[tuple[str, float, float]], list[tuple[str, float]]]:
    rock, rare = [], []
    for block in re.findall("<MaterialComponent(.*?)>", xml, re.DOTALL):
        attrs = dict(re.findall('([\\w.]+)="([^"]*)"', block))
        if attrs.get("_enabled", "1") != "1" or "material_name" not in attrs:
            continue
        if attrs.get("is_rare") == "1":
            if float(attrs.get("limit_min_y", 0)) <= RARE_LIMIT_Y:
                rare.append(
                    (attrs["material_name"], float(attrs.get("rare_polka_probability", 0.1)))
                )
        else:
            rock.append(
                (attrs["material_name"], float(attrs["material_min"]), float(attrs["material_max"]))
            )
    return rock, rare


def biome_from_wak(wak: Wak, name: str, catalog: Catalog) -> Biome:
    xml = wak.text(f"data/biome/{name}.xml") or ""
    template = re.search('wang_template_file="([^"]+)"', xml)
    script = re.search('lua_script="([^"]+)"', xml)
    if not template:
        msg = f"{name} is not a wang tile biome"
        raise ValueError(msg)
    image = np.asarray(Image.open(io.BytesIO(wak.read(template.group(1)))).convert("RGB"))
    tileset = parse_template(image)
    lua = wak.text(script.group(1)) if script else ""
    rock, rare = _biome_rocks(xml)
    random_colors = {
        _color(m.group(1)): [_color(c) for c in m.group(2).split(",")]
        for m in re.finditer('<RandomColor input_color="(\\w+)" output_colors="([\\w,]+)"', xml)
    }
    return Biome(
        name,
        tileset,
        _biome_materials(catalog),
        _biome_spawns(wak, lua or ""),
        rock or [("rock_static", 0.0, 9.0)],
        rare,
        random_colors,
    )


@lru_cache(maxsize=4)
def load_biome(name: str = "coalmine", game_dir: str | None = None) -> Biome | None:
    path = find_game_data(game_dir)
    if path is None:
        warnings.warn(
            "Noita's data.wak wasn't found (set NOITA_DIR): levels at difficulty 0.9+ "
            "use generated caves instead of the real biome",
            stacklevel=2,
        )
        return None
    return biome_from_wak(Wak(path), name, load_catalog())


def _noise(rows: int, cols: int, rng: random.Random, scale: int = 8) -> np.ndarray:
    gy, gx = rows // scale + 2, cols // scale + 2
    grid = np.array([[rng.random() for _ in range(gx)] for _ in range(gy)])
    ys, xs = np.arange(rows) / scale, np.arange(cols) / scale
    y0, x0 = ys.astype(int), xs.astype(int)
    fy, fx = (ys - y0)[:, None], (xs - x0)[None, :]
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    a, b = grid[y0][:, x0], grid[y0][:, x0 + 1]
    c, d = grid[y0 + 1][:, x0], grid[y0 + 1][:, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


@dataclass
class _Paint:
    biome: Biome
    raw: np.ndarray
    grid: list[list[str | None]]
    picked: dict[tuple[int, int, int], int]
    spawns: list[tuple[int, int, str]]
    rng: random.Random

    def cell(self, r: int, c: int) -> None:
        color = int(self.raw[r, c])
        side = self.biome.tileset.short_side
        if color in self.biome.random_colors:
            choices = self.biome.random_colors[color]
            key = (color, c // side, r // side)
            if key not in self.picked:
                self.picked[key] = self.rng.randrange(len(choices))
            color = choices[self.picked[key]]
        red, green, blue = color >> 16, color >> 8 & 255, color & 255
        if color in self.biome.spawns:
            self.spawns.append((c, r, self.biome.spawns[color]))
            self.grid[r][c] = "air"
        elif color in self.biome.materials and color not in {AIR, ROCK}:
            self.grid[r][c] = self.biome.materials[color]
        elif red == green == blue:
            self.grid[r][c] = "rock" if red >= ROCK_LUMA else "air"


def _fill_unknown(grid: list[list[str | None]], rows: int, cols: int) -> None:
    for _ in range(FILL_PASSES):
        for r in range(rows):
            for c in range(cols):
                if grid[r][c] is None:
                    near = [
                        grid[y][x]
                        for y, x in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1))
                        if 0 <= y < rows and 0 <= x < cols and grid[y][x] is not None
                    ]
                    if near:
                        grid[r][c] = max(set(near), key=near.count)


def _rare_blobs(
    biome: Biome, rows: int, cols: int, rng: random.Random
) -> dict[tuple[int, int], str]:
    blobs = set()
    for material, chance in biome.rare:
        for by in range(0, rows, BLOB_STEP):
            for bx in range(0, cols, BLOB_STEP):
                if rng.random() < chance * 0.5:
                    cy, cx, radius = (
                        by + rng.randrange(BLOB_STEP),
                        bx + rng.randrange(BLOB_STEP),
                        rng.choice((1, 1, 2)),
                    )
                    for y in range(cy - radius, cy + radius + 1):
                        for x in range(cx - radius, cx + radius + 1):
                            if 0 <= y < rows and 0 <= x < cols:
                                blobs.add((y, x, material))
    return {(y, x): m for y, x, m in blobs}


def _realize(
    biome: Biome,
    grid: list[list[str | None]],
    rare: dict[tuple[int, int], str],
    noise: np.ndarray,
) -> list[list[str]]:
    rows, cols = len(grid), len(grid[0])
    out = []
    for r in range(rows):
        row = []
        for c in range(cols):
            material = grid[r][c] or "rock"
            if material == "rock":
                material = rare.get((r, c)) or next(
                    (m for m, lo, hi in biome.rock if lo <= noise[r, c] <= hi), biome.rock[-1][0]
                )
            row.append(material)
        out.append(row)
    return out


def terrain(
    biome: Biome, cols: int, rows: int, rng: random.Random
) -> tuple[list[list[str]], list[tuple[int, int, str]]]:
    raw = generate(biome.tileset, cols, rows, rng)
    noise = 0.45 + 1.15 * _noise(rows, cols, rng)
    grid: list[list[str | None]] = [[None] * cols for _ in range(rows)]
    spawns: list[tuple[int, int, str]] = []
    picked: dict[tuple[int, int, int], int] = {}
    paint = _Paint(biome, raw, grid, picked, spawns, rng)
    for r in range(rows):
        for c in range(cols):
            paint.cell(r, c)
    _fill_unknown(grid, rows, cols)
    rare = _rare_blobs(biome, rows, cols, rng)
    return _realize(biome, grid, rare, noise), spawns


def _pick(table: list[dict], rng: random.Random) -> tuple[str, int]:
    total = sum(e["prob"] for e in table)
    roll, acc = rng.random() * total, 0.0
    for entry in table:
        acc += entry["prob"]
        if roll <= acc:
            return entry["entity"], rng.randint(entry["min"], max(entry["min"], entry["max"]))
    return "", 0


def _area_name(task: "LevelTask") -> str:
    code = CODES.get(task.skill, "xx")
    difficulty = round(task.difficulty * 100)
    mix = round(task.mix * 100)
    natural = round(task.natural * 100)
    return f"sk_{code}_d{difficulty:03d}_m{mix:03d}_n{natural:03d}_s{task.seed}"


def _wall_grid(grid: list[list[str]], cols: int, rows: int) -> None:
    for c in range(cols):
        grid[0][c] = grid[rows - 1][c] = "rock_static"
    for r in range(rows):
        grid[r][0] = grid[r][cols - 1] = "rock_static"


def _open_cell(catalog: Catalog, grid: list[list[str]], c: int, r: int) -> bool:
    rows, cols = len(grid), len(grid[0])
    return (
        0 < r < rows
        and 0 <= c < cols
        and catalog.kind(grid[r][c]) in {"air", "gas"}
        and catalog.kind(grid[r - 1][c]) in {"air", "gas"}
    )


def _stands(catalog: Catalog, grid: list[list[str]], c: int, r: int) -> bool:
    rows = len(grid)
    return (
        _open_cell(catalog, grid, c, r)
        and r + 1 < rows
        and catalog.kind(grid[r + 1][c]) in {"solid", "powder", "rigid"}
    )


def _enemy_scale(task: "LevelTask", t: float) -> float:
    if task.skill in {"evade", "survive", "combat"}:
        return 0.6 + 0.4 * t
    return (0.25 + 0.75 * t) * max(task.mix, 0.4)


def _place_area_enemies(
    level: Level,
    biome: Biome,
    catalog: Catalog,
    grid: list[list[str]],
    placed: tuple[list[tuple[int, int, str]], random.Random, tuple[int, int, float]],
) -> None:
    spawn_points, rng, spawn = placed
    sc, sr, enemy_scale = spawn
    cols, rows = level.cols, level.rows
    for c, r, function in spawn_points:
        which = ENEMY_SPAWNS.get(function)
        if not which or not (0 < c < cols - 1 and 0 < r < rows - 2):
            continue
        v = r / rows
        chance = 2.1 * v + 0.2 if which == "small_enemies" else 1.75 * v - 0.1
        if abs(c - sc) + abs(r - sr) < SPAWN_GAP or rng.random() > chance * enemy_scale:
            continue
        path, count = _pick(catalog.spawn_table(biome.name, which), rng)
        if not path or not catalog.has_entity(path):
            continue
        row = r
        while row + 1 < rows - 1 and catalog.kind(grid[row + 1][c]) in {"air", "gas"}:
            row += 1
        if catalog.kind(grid[row + 1][c]) == "liquid" or catalog.is_hazard(grid[row + 1][c]):
            continue
        for _ in range(min(count, MAX_ENEMY_COPIES)):
            x, y = level.center(c, row)
            level.entities.append(Entity(path, x + rng.uniform(-3, 3), y, "enemy"))


def _place_area_gold(
    level: Level, reached: list[tuple[int, int]], rng: random.Random, t: float
) -> None:
    level.objective, level.require = "collect_gold", ["reach_goal"]
    for c, r in rng.sample(reached, min(len(reached), 3 + round(3 * t))):
        level.entities.append(
            Entity(
                "data/entities/items/pickup/goldnugget_50.xml",
                *level.center(c, r),
                "gold",
                GOLD_VALUE,
            )
        )


def _finish_area(level: Level, task: "LevelTask", biome: Biome, reach: Reach) -> None:
    if level.objective == "survive":
        level.seconds = float(10 + 20 * task.difficulty)
    else:
        steps = 20 + 0.6 * reach.goal_steps * (2 - task.difficulty)
        level.seconds = float(min(180, 5 * math.ceil(steps / 5)))
    level.meta.update(
        skills=sorted({task.skill, "area"}),
        focus=task.skill,
        difficulty=task.difficulty,
        mix=task.mix,
        natural=1.0,
        seed=task.seed,
        built=[f"area:{biome.name}"],
        source="biome",
        reach=reach.features(),
        max_rise=reach.max_rise,
    )


def make_area(
    task: "LevelTask", biome: Biome, catalog: Catalog | None = None, attempts: int = AREA_ATTEMPTS
) -> Level:
    catalog = catalog or load_catalog()
    t = min(1.0, max(0.0, (task.difficulty - 0.9) / 0.1))
    cols, rows = 52 + round(44 * t), 40 + round(32 * t)
    enemy_scale = _enemy_scale(task, t)
    problems = []
    for attempt in range(attempts):
        rng = random.Random(  # noqa: S311
            f"area:{biome.name}:{task.difficulty:.4f}:{task.seed}:{task.skill}:{attempt}"
        )
        grid, spawn_points = terrain(biome, cols, rows, rng)
        _wall_grid(grid, cols, rows)
        palette = sorted({m for row in grid for m in row} | {"air"}, key=lambda m: (m != "air", m))
        index = {m: i for i, m in enumerate(palette)}
        level = Level(
            _area_name(task),
            cols,
            rows,
            CELL,
            palette=palette,
            tiles=[index[m] for row in grid for m in row],
            objective="reach_goal",
        )
        starts = [
            (c, r)
            for r in range(2, rows // 3)
            for c in range(2, cols - 2)
            if _stands(catalog, grid, c, r)
        ]
        if not starts:
            problems.append("no place to start")
            continue
        sc, sr = rng.choice(starts)
        level.spawn = level.center(sc, sr)
        probe = check(level, catalog)
        reached = [(c, r) for c, r in probe.reached if _stands(catalog, grid, c, r)]
        depth = max((r for _, r in reached), default=sr)
        if depth - sr < rows * (0.35 + 0.25 * t):
            problems.append(f"only {depth - sr} rows to descend")
            continue
        deepest = sorted(reached, key=lambda p: -p[1])[: max(3, len(reached) // 20)]
        gc, gr = rng.choice(deepest)
        level.goal_cells(max(1, gc - 1), gr - 2, min(cols - 2, gc + 1), gr)
        _place_area_enemies(level, biome, catalog, grid, (spawn_points, rng, (sc, sr, enemy_scale)))
        if task.skill == "survive":
            level.objective, level.goal = "survive", None
        if task.skill == "collect":
            _place_area_gold(level, reached, rng, t)
        level.compact()
        issue = level.problem()
        reach = check(level, catalog) if issue is None else None
        if issue or reach is None or not reach.ok:
            unmet = "unreachable: " + ", ".join(reach.unmet) if reach is not None else issue
            problems.append(unmet or "unreachable")
            continue
        _finish_area(level, task, biome, reach)
        return level
    msg = f"no {biome.name} area for {task}: {'; '.join(problems[-5:])}"
    raise RuntimeError(msg)
