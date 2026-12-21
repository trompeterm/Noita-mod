"""What Noita has to build levels from: every material, enemy, gold pickup, biome spawn
table and vanilla pixel scene, read from the game's own data.wak.

    noita-rl catalog --game-dir "C:/Program Files (x86)/Steam/steamapps/common/Noita"

writes src/noita_rl/levels/data/catalog.json (names, kinds and spawn weights only, no game
art). The level generator and validator read it through `load_catalog()`. Without a
catalog file, a small built-in one (the editor's materials and a few Mines enemies) is used,
so the generator works anywhere; build the full one once per machine that has the game.

Material kinds, from materials.xml (cell_type, liquid_static, liquid_sand):
    air, solid (static terrain), powder (falls: sand, soil, coal), liquid, gas, fire,
    rigid (box2d bodies such as brick: they fall as one piece)
"""

from __future__ import annotations

import argparse
import json
import re
import struct
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

CATALOG_PATH = Path(__file__).with_name("data") / "catalog.json"
# The main path down, shallowest first: an enemy's tier is where it first spawns.
MAIN_PATH = ("coalmine", "excavationsite", "snowcave", "snowcastle", "rainforest", "vault", "crypt")
HAZARD_TAGS = {"[lava]", "[acid]", "[radioactive]", "[fire_lava]"}
HAZARD_NAMES = {"poison", "cursed_liquid", "lava", "acid", "radioactive_liquid"}

# Enough to generate levels without the game files (names checked against Noita 2024+).
BUILTIN: dict[str, Any] = {
    "source": "builtin",
    "materials": {
        "air": {"kind": "air"},
        "rock_static": {"kind": "solid", "wang_color": "ff353923"},
        "rock_hard": {"kind": "solid", "wang_color": "ff003344"},
        "wood_static": {"kind": "solid", "wang_color": "ff413f24"},
        "steel_static": {"kind": "solid", "wang_color": "ff404041"},
        "snow_static": {"kind": "solid", "wang_color": "ffebebec"},
        "ice_static": {"kind": "solid", "wang_color": "ffcff7c8"},
        "gold_static": {"kind": "solid", "wang_color": "ff4aaf41"},
        "templebrick_static": {"kind": "solid", "wang_color": "ff786c42"},
        "water": {"kind": "liquid", "wang_color": "902f554c"},
        "lava": {"kind": "liquid", "hazard": True, "wang_color": "ffff6000"},
        "acid": {"kind": "liquid", "hazard": True, "wang_color": "4b00ff12"},
        "radioactive_liquid": {"kind": "liquid", "hazard": True, "wang_color": "4400ff33"},
        "oil": {"kind": "liquid", "wang_color": "ff3b3b3c"},
        "sand": {"kind": "powder", "wang_color": "ffebcd00"},
        "soil": {"kind": "powder", "wang_color": "ff36311e"},
        "coal": {"kind": "powder", "wang_color": "ff505052"},
    },
    "enemies": {
        "data/entities/animals/zombie_weak.xml": {"tier": 0, "hp": 0.2},
        "data/entities/animals/zombie.xml": {"tier": 1, "hp": 0.6},
        "data/entities/animals/slimeshooter_weak.xml": {"tier": 0},
        "data/entities/animals/slimeshooter.xml": {"tier": 1},
        "data/entities/animals/miner_weak.xml": {"tier": 0},
        "data/entities/animals/shotgunner_weak.xml": {"tier": 0},
        "data/entities/animals/longleg.xml": {"tier": 0},
    },
    "gold": {"data/entities/items/pickup/goldnugget_10.xml": 10,
             "data/entities/items/pickup/goldnugget_50.xml": 50,
             "data/entities/items/pickup/goldnugget_200.xml": 200},
    "spawn_tables": {},
    "pixel_scenes": {},
}


# ----- reading data.wak ---------------------------------------------------------------------


class Wak:
    """Noita's data archive: a table of (offset, size, name), then the files' bytes."""

    def __init__(self, path: Path) -> None:
        self.data = Path(path).read_bytes()
        _, count, _, _ = struct.unpack_from("<4I", self.data, 0)
        self.index: dict[str, tuple[int, int]] = {}
        pos = 16
        for _ in range(count):
            offset, size, name_len = struct.unpack_from("<3I", self.data, pos)
            pos += 12
            name = self.data[pos:pos + name_len].decode("utf-8", "replace")
            pos += name_len
            self.index[name] = (offset, size)

    def names(self) -> list[str]:
        return list(self.index)

    def read(self, name: str) -> bytes | None:
        entry = self.index.get(name)
        return None if entry is None else self.data[entry[0]:entry[0] + entry[1]]

    def text(self, name: str) -> str | None:
        data = self.read(name)
        return None if data is None else data.decode("utf-8", "replace")


def png_size(data: bytes | None) -> tuple[int, int] | None:
    if not data or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", data[16:24])


def find_wak(game_dir: Path) -> Path:
    path = Path(game_dir) / "data" / "data.wak"
    if not path.is_file():
        raise FileNotFoundError(f"No data/data.wak under {game_dir}: give the Noita install directory")
    return path


# ----- building the catalog -----------------------------------------------------------------

_ATTRS = re.compile(r'([\w.]+)\s*=\s*"([^"]*)"')


def _materials(xml: str) -> dict[str, dict[str, Any]]:
    raw: dict[str, dict[str, str]] = {}
    for body in re.findall(r"<CellData(?:Child)?\s([^>]*?)/?>", xml, re.S):
        attrs = dict(_ATTRS.findall(body))
        if "name" in attrs:
            raw[attrs["name"]] = attrs

    def resolved(name: str, depth: int = 0) -> dict[str, str]:
        attrs = raw.get(name, {})
        parent = attrs.get("_parent")
        if parent and parent in raw and depth < 20:
            return {**resolved(parent, depth + 1), **attrs}
        return dict(attrs)

    out = {}
    for name in raw:
        a = resolved(name)
        tags = [t for t in a.get("tags", "").split(",") if t]
        cell_type = a.get("cell_type", "liquid")
        if name == "air":
            kind = "air"
        elif cell_type in ("gas", "fire"):
            kind = cell_type
        elif cell_type == "solid":
            kind = "rigid"
        elif a.get("liquid_static") == "1":
            kind = "solid"
        elif a.get("liquid_sand") == "1":
            kind = "powder"
        else:
            kind = "liquid"
        entry: dict[str, Any] = {"kind": kind, "wang_color": a.get("wang_color", "").lower(), "tags": tags}
        if a.get("durability"):
            entry["durability"] = int(float(a["durability"]))
        if HAZARD_TAGS & set(tags) or name in HAZARD_NAMES:
            entry["hazard"] = True
        out[name] = entry
    return out


def _strip_lua_comments(source: str) -> str:
    source = re.sub(r"--\[(=*)\[.*?\]\1\]", "", source, flags=re.S)
    return re.sub(r"--[^\n]*", "", source)


_SPAWN_ENTRY = re.compile(
    r"\{\s*prob\s*=\s*([\d.]+)\s*,\s*min_count\s*=\s*(\d+)\s*,\s*max_count\s*=\s*(\d+)\s*,"
    r"\s*entity\s*=\s*\"([^\"]*)\"", re.S)


def _spawn_tables(source: str) -> dict[str, list[dict[str, Any]]]:
    source = _strip_lua_comments(source)
    tables = {}
    for table in ("g_small_enemies", "g_big_enemies"):
        match = re.search(table + r"\s*=\s*\{", source)
        if not match:
            continue
        depth, end = 1, match.end()
        while depth and end < len(source):
            depth += {"{": 1, "}": -1}.get(source[end], 0)
            end += 1
        entries = [{"prob": float(p), "min": int(lo), "max": int(hi), "entity": entity}
                   for p, lo, hi, entity in _SPAWN_ENTRY.findall(source[match.end():end])]
        if entries:
            tables[table[2:]] = entries
    return tables


def _entity_info(wak: Wak, path: str, depth: int = 0) -> dict[str, Any]:
    """Tags and hp of an entity file, following <Base file=...> (the child's values win)."""
    text = wak.text(path) or ""
    root = re.search(r"<Entity\b([^>]*)>", text)
    tags = set(filter(None, (dict(_ATTRS.findall(root[1])).get("tags", "") if root else "").split(",")))
    hp = None
    damage = re.search(r"<DamageModelComponent\b([^>]*)>", text, re.S)
    if damage:
        value = dict(_ATTRS.findall(damage[1])).get("hp")
        hp = float(value) if value else None
    base = re.search(r'<Base\s+file="([^"]+)"', text)
    if base and depth < 10:
        inherited = _entity_info(wak, base[1], depth + 1)
        tags |= set(inherited["tags"])
        hp = hp if hp is not None else inherited.get("hp")
    return {"tags": sorted(tags), "hp": hp}


def build_catalog(game_dir: Path) -> dict[str, Any]:
    wak = Wak(find_wak(game_dir))
    catalog: dict[str, Any] = {"source": str(find_wak(game_dir)), "materials": _materials(wak.text("data/materials.xml") or "")}

    tables, scenes = {}, {}
    for name in sorted(wak.names()):
        match = re.fullmatch(r"data/scripts/biomes/([a-z0-9_]+)\.lua", name)
        if not match:
            continue
        source = wak.text(name) or ""
        found = _spawn_tables(source)
        if found:
            tables[match[1]] = found
        listed = []
        for block in re.findall(r"\{[^{}]*material_file\s*=[^{}]*\}", _strip_lua_comments(source)):
            attrs = dict(re.findall(r"(\w+)\s*=\s*\"([^\"]*)\"", block))
            size = png_size(wak.read(attrs.get("material_file", "")))
            if size:
                listed.append({"material_file": attrs["material_file"], "visual_file": attrs.get("visual_file", ""),
                               "background_file": attrs.get("background_file", ""), "size": list(size)})
        if listed:
            scenes[match[1]] = listed
    catalog["spawn_tables"], catalog["pixel_scenes"] = tables, scenes

    tier: dict[str, int] = {}
    for depth, biome in enumerate(MAIN_PATH):
        for entries in tables.get(biome, {}).values():
            for entry in entries:
                if entry["entity"] and entry["max"] > 0:
                    tier.setdefault(entry["entity"], depth)
    enemies = {}
    for name in sorted(wak.names()):
        if re.fullmatch(r"data/entities/animals/[a-z0-9_]+\.xml", name):
            info = _entity_info(wak, name)
            if "enemy" in info["tags"] or name in tier:
                enemies[name] = {"tier": tier.get(name), "hp": info["hp"], "tags": info["tags"]}
    catalog["enemies"] = enemies
    catalog["gold"] = {}
    for name in wak.names():
        match = re.fullmatch(r"data/entities/items/pickup/goldnugget_(\d+)\.xml", name)
        if match:
            catalog["gold"][name] = int(match[1])
    return catalog


# ----- using it -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Catalog:
    data: dict[str, Any]

    @property
    def materials(self) -> dict[str, dict[str, Any]]:
        return self.data["materials"]

    @property
    def enemies(self) -> dict[str, dict[str, Any]]:
        return self.data["enemies"]

    @property
    def gold(self) -> dict[str, int]:
        return self.data["gold"]

    def kind(self, material: str) -> str:
        """air, solid, powder, liquid, gas, fire, rigid; 'solid' for unknown *_static names."""
        info = self.materials.get(material)
        if info:
            return info["kind"]
        return "solid" if material.endswith("_static") else "unknown"

    def is_hazard(self, material: str) -> bool:
        return bool(self.materials.get(material, {}).get("hazard")) or material in HAZARD_NAMES

    def has_material(self, material: str) -> bool:
        return material in self.materials

    def has_entity(self, path: str) -> bool:
        return path in self.enemies or path in self.gold or self.data["source"] == "builtin"

    def enemies_up_to(self, tier: int) -> list[str]:
        """Enemies that spawn on the main path no deeper than `tier` (0 = the Mines)."""
        return sorted(p for p, e in self.enemies.items() if e.get("tier") is not None and e["tier"] <= tier)

    def spawn_table(self, biome: str, which: str = "small_enemies") -> list[dict[str, Any]]:
        return self.data["spawn_tables"].get(biome, {}).get(which, [])


@lru_cache(maxsize=4)
def load_catalog(path: str | None = None) -> Catalog:
    file = Path(path) if path else CATALOG_PATH
    if file.is_file():
        return Catalog(json.loads(file.read_text(encoding="utf-8")))
    return Catalog(BUILTIN)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--game-dir", required=True, type=Path, help="Noita install directory (holds data/data.wak)")
    parser.add_argument("--out", type=Path, default=CATALOG_PATH, help=f"Output JSON (default {CATALOG_PATH})")


def run(args: argparse.Namespace) -> int:
    catalog = build_catalog(args.game_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(catalog, indent=1, sort_keys=True), encoding="utf-8")
    kinds: dict[str, int] = {}
    for info in catalog["materials"].values():
        kinds[info["kind"]] = kinds.get(info["kind"], 0) + 1
    print(f"Wrote {args.out}: {len(catalog['materials'])} materials {kinds}, {len(catalog['enemies'])} enemies, "
          f"{len(catalog['spawn_tables'])} biome spawn tables, "
          f"{sum(len(v) for v in catalog['pixel_scenes'].values())} pixel scenes")
    load_catalog.cache_clear()
    return 0
