import json
from pathlib import Path

from noita_rl.catalog.cave import LAVA, WATER, Skill, build_cave, placeholder
from noita_rl.catalog.curriculum import curriculum_named
from noita_rl.catalog.nre3 import Room, encode, problem


def _stamp_hazard_near_spawn(room: Room, material: int) -> None:
    w, h = room.width, room.height
    sx, sy = (room.spawn - 1) % w, (room.spawn - 1) // w
    for dx in (1, 2, 3):
        x = sx + dx
        if x >= w - 1:
            continue
        room.tiles[sy * w + x] = material
        if sy + 1 < h:
            room.tiles[(sy + 1) * w + x] = material


def _dump_builtin(skill: Skill, name: str, seed: int) -> str:
    room = build_cave(skill=skill, difficulty=0, seed=seed, name=name)
    if skill is Skill.LAVA:
        _stamp_hazard_near_spawn(room, LAVA)
    elif skill is Skill.WATER:
        _stamp_hazard_near_spawn(room, WATER)
    err = problem(room)
    if err:
        msg = f"{name}: {err}"
        raise ValueError(msg)
    return encode(room)


def resolve_blueprint(name: str) -> str:
    if name.startswith(("NRE1:", "NRE2:", "NRE3:", "NRL1;")):
        return name
    builtin: str | None = None
    if name == "flat":
        builtin = encode(build_cave(skill=Skill.GAP, difficulty=0, seed=1, name="flat"))
    elif name == "step":
        builtin = encode(build_cave(skill=Skill.GAP, difficulty=0, seed=2, name="step"))
    elif name == "lava":
        builtin = _dump_builtin(Skill.LAVA, "lava", 3)
    elif name == "water":
        builtin = _dump_builtin(Skill.WATER, "water", 4)
    elif name == "enemies":
        builtin = _dump_builtin(Skill.ENEMIES, "enemies", 5)
    elif name in {s.value for s in Skill}:
        builtin = encode(build_cave(skill=Skill(name), difficulty=0, seed=0, name=name))
    if builtin is None:
        msg = f"Unknown room {name!r}"
        raise ValueError(msg)
    return builtin


def load_course(course: str | list[str] | None) -> list[str]:
    if not course:
        return [placeholder()]
    if isinstance(course, (list, tuple)):
        return [resolve_blueprint(item) for item in course]
    if isinstance(course, str) and course.endswith(".json"):
        raw = json.loads(Path(course).read_text(encoding="utf-8"))
        return [str(r) for r in raw["rooms"]]
    if curriculum_named(str(course)) is not None:
        return [placeholder()]
    return [resolve_blueprint(n.strip()) for n in str(course).split(",") if n.strip()]
