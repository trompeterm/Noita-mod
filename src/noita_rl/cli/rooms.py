import contextlib
import json
from pathlib import Path

from noita_rl.catalog.cave import Skill, build_cave
from noita_rl.catalog.load import resolve_blueprint
from noita_rl.catalog.nre3 import OBJECTIVE_NAMES, TIME_LIMITS, decode, encode
from noita_rl.catalog.preview import preview_curriculum, write_bank
from noita_rl.cli.paths import CATALOG_DIR, under_output

ENCODE_NAMES = sorted({s.value for s in Skill} | {"flat", "step"})


def encode_room(builtin: str, out: Path | None = None, *, seed: int = 0) -> int:
    if builtin in {s.value for s in Skill}:
        room = build_cave(skill=Skill(builtin), difficulty=0, seed=seed, name=builtin)
    else:
        room = decode(resolve_blueprint(builtin))
    course = {"rooms": [encode(room)]}
    text = json.dumps(course, indent=2) + "\n"
    if out:
        path = under_output(out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"Wrote {path} ({room.name})")
    else:
        print(text, end="")
    return 0


def show(blueprint: str) -> int:
    name_or_bp = blueprint
    if name_or_bp in {s.value for s in Skill}:
        name_or_bp = encode(
            build_cave(skill=Skill(name_or_bp), difficulty=0, seed=0, name=name_or_bp)
        )
    else:
        with contextlib.suppress(ValueError):
            name_or_bp = resolve_blueprint(name_or_bp)
    try:
        room = decode(name_or_bp)
    except ValueError:
        print("Expected NRE blueprint, skill name, or built-in name")
        return 1
    obj = OBJECTIVE_NAMES[int(room.objective) - 1]
    seconds = TIME_LIMITS[room.time - 1] if 1 <= room.time <= len(TIME_LIMITS) else "?"
    goal = (
        "-" if room.goal is None else f"{room.goal.x0},{room.goal.y0},{room.goal.x1},{room.goal.y1}"
    )
    print(
        f"name={room.name}  size={room.width}x{room.height}  objective={obj}  time_limit={seconds}s"
    )
    print(f"spawn_cell={room.spawn}  goal={goal}")
    preview_len = 120
    print(name_or_bp[:preview_len] + ("..." if len(name_or_bp) > preview_len else ""))
    return 0


def preview_cmd(
    curriculum: str = "skills",
    out: Path | None = None,
    seeds: int = 4,
    difficulties: int = 4,
) -> int:
    out_dir = under_output(out) if out is not None else CATALOG_DIR
    if curriculum != "skills":
        print("Only skills curriculum preview is implemented")
        return 1
    paths = preview_curriculum(out_dir, seeds=seeds, difficulties=difficulties)
    print(f"Wrote {len(paths)} previews to {out_dir.resolve()}")
    return 0


def bank_cmd(out: Path | None = None, seeds: int = 32) -> int:
    path = write_bank(under_output(out) if out is not None else CATALOG_DIR / "bank", seeds=seeds)
    print(f"Wrote bank manifest {path.resolve()}")
    return 0
