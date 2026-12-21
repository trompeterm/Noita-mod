import json
import random
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw

from noita_rl.catalog.cave import (
    COMPOSE_PAIRS,
    SKILLS,
    Skill,
    air_ratio,
    build_cave,
    steel_ratio,
)
from noita_rl.catalog.curriculum import Curriculum
from noita_rl.catalog.nre3 import Material, Room, encode, problem

if TYPE_CHECKING:
    from pathlib import Path

_MAX_STEEL_RATIO = 0.2
_MIN_AIR_RATIO = 0.04
_MAX_AIR_RATIO = 0.55

_PALETTE = {
    Material.AIR: (20, 20, 30),
    Material.ROCK: (90, 70, 55),
    Material.WOOD: (120, 80, 40),
    Material.STEEL: (60, 60, 70),
    Material.WATER: (40, 80, 200),
    Material.LAVA: (220, 80, 20),
    Material.SNOW: (220, 220, 240),
    Material.GOLD: (200, 180, 40),
}
_ENTITY = {1: (255, 100, 100), 2: (200, 50, 50), 3: (255, 220, 80)}


@dataclass(frozen=True)
class BankRow:
    name: str
    skill: str
    difficulty: int
    seed: int
    width: int
    height: int
    objective: str
    png: str
    second: str | None = None
    air: float = 0.0
    steel: float = 0.0


def room_image(room: Room, scale: int = 4) -> Image.Image:
    img = Image.new("RGB", (room.width * scale, room.height * scale))
    draw = ImageDraw.Draw(img)
    for y in range(room.height):
        for x in range(room.width):
            color = _PALETTE[Material(room.tiles[y * room.width + x])]
            idx = y * room.width + x + 1
            if (
                room.goal
                and room.goal.x0 <= x <= room.goal.x1
                and room.goal.y0 <= y <= room.goal.y1
            ):
                color = (80, 200, 255)
            if idx == room.spawn:
                color = (80, 255, 120)
            if idx in room.objects:
                color = _ENTITY.get(room.objects[idx], color)
            x0, y0 = x * scale, y * scale
            draw.rectangle((x0, y0, x0 + scale - 1, y0 + scale - 1), fill=color)
    return img


def write_preview(room: Room, path: "Path") -> None:
    steel = steel_ratio(room.tiles)
    if steel > _MAX_STEEL_RATIO:
        msg = f"steel-heavy layout {room.name}"
        raise ValueError(msg)
    air = air_ratio(room.tiles)
    if air < _MIN_AIR_RATIO or air > _MAX_AIR_RATIO:
        msg = f"not a cave {room.name}: air={air:.3f}"
        raise ValueError(msg)
    err = problem(room)
    if err:
        msg = f"{room.name}: {err}"
        raise ValueError(msg)
    path.parent.mkdir(parents=True, exist_ok=True)
    room_image(room).save(path)


def _row(room: Room, skill: Skill, difficulty: int, seed: int, second: Skill | None) -> BankRow:
    return BankRow(
        name=room.name,
        skill=skill.value,
        difficulty=difficulty,
        seed=seed,
        width=room.width,
        height=room.height,
        objective=room.objective.name,
        png=f"{room.name}.png",
        second=None if second is None else second.value,
        air=round(air_ratio(room.tiles), 4),
        steel=round(steel_ratio(room.tiles), 4),
    )


def write_bank(out_dir: "Path", *, seeds: int = 32) -> "Path":
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[BankRow] = []
    hashes: set[str] = set()
    for skill in SKILLS:
        for d in range(4):
            for seed in range(seeds):
                room = build_cave(skill=skill, difficulty=d, seed=seed)
                write_preview(room, out_dir / f"{room.name}.png")
                hashes.add(encode(room))
                rows.append(_row(room, skill, d, seed, None))
    for a, b in COMPOSE_PAIRS:
        for seed in range(seeds):
            d = 2 + (seed % 2)
            room = build_cave(skill=a, difficulty=d, seed=1000 + seed, second=b)
            write_preview(room, out_dir / f"{room.name}.png")
            hashes.add(encode(room))
            rows.append(_row(room, a, d, 1000 + seed, b))
    cols, cell_w, cell_h = 16, 64, 40
    n = min(256, len(rows))
    step = max(1, len(rows) // n)
    samples = rows[::step][:n]
    rows_n = (len(samples) + cols - 1) // cols
    montage = Image.new("RGB", (cols * cell_w, rows_n * cell_h), (10, 10, 12))
    for i, row in enumerate(samples):
        im = Image.open(out_dir / row.png).resize((cell_w, cell_h))
        montage.paste(im, ((i % cols) * cell_w, (i // cols) * cell_h))
    montage_path = out_dir / "montage.png"
    montage.save(montage_path)
    manifest = {
        "rooms": len(rows),
        "unique_blueprints": len(hashes),
        "montage": montage_path.name,
        "air_min": min(r.air for r in rows),
        "air_max": max(r.air for r in rows),
        "steel_max": max(r.steel for r in rows),
        "entries": [asdict(r) for r in rows],
    }
    path = out_dir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return path


def preview_curriculum(out_dir: "Path", *, seeds: int = 4, difficulties: int = 4) -> list["Path"]:
    paths: list[Path] = []
    for skill in SKILLS:
        for d in range(difficulties):
            for seed in range(seeds):
                room = build_cave(skill=skill, difficulty=d, seed=seed)
                path = out_dir / f"{room.name}.png"
                write_preview(room, path)
                paths.append(path)
    rng = random.Random(0)
    curr = Curriculum()
    for i in range(8):
        assign = curr.sample(rng)
        path = out_dir / f"sample_{i}_{assign.mix}_{assign.room.name}.png"
        write_preview(assign.room, path)
        paths.append(path)
    return paths
