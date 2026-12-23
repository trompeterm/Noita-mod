import tomllib
from typing import TYPE_CHECKING

import numpy as np

from noita_rl.curriculum import Task, make_curriculum, sample_task
from noita_rl.game.modsettings import (
    default_mod_settings_path,
    parse_mod_settings,
    write_mod_settings,
)
from noita_rl.levels.compose import LevelTask, describe, make_level

if TYPE_CHECKING:
    from pathlib import Path

    from noita_rl.levels.level import Level

COURSE_SLOTS = 9
COURSE_ROOMS = 12
TOUR_EPISODE_CAP = 100000
TOUR_MIX = 0.6
AREA_FROM = 0.9


def mix_skills(text: str) -> tuple[tuple[str, float], ...]:
    pairs = []
    for item in filter(None, (text or "").split(",")):
        name, _, value = item.partition("=")
        pairs.append((name.strip(), float(value) if value else 1.0))
    return tuple(pairs)


def generated_levels(
    skill: str,
    difficulty: float,
    *,
    seed: int,
    count: int,
    mix: float,
    mix_text: str,
    natural: float,
    library: float,
) -> list["Level"]:
    return [
        make_level(
            LevelTask(
                skill,
                difficulty,
                seed + i,
                mix=mix,
                mix_skills=mix_skills(mix_text),
                natural=natural,
                library=library,
            )
        )
        for i in range(count)
    ]


def _task_level(task: Task) -> "Level":
    if task.track != "skills":
        msg = 'The tour needs a skills-track curriculum (track = "skills" or skill_ladder)'
        raise SystemExit(msg)
    return make_level(
        LevelTask(
            task.skill,
            task.difficulty,
            task.seed,
            mix=task.mix,
            mix_skills=task.mix_skills,
            natural=task.natural,
            library=task.library,
            library_path=task.library_path,
        )
    )


def _finale(seed: int, areas: int) -> list["Level"]:
    finale = []
    for i in range(areas):
        d = round(AREA_FROM + 0.1 * (i + 1) / areas, 4) if areas > 1 else 1.0
        d = AREA_FROM if i == 0 else d
        skill = ("descend", "collect", "evade")[i % 3]
        level = make_level(
            LevelTask(
                skill,
                d,
                seed + i,
                mix=TOUR_MIX,
                mix_skills=(("jump", 1.0), ("fly", 1.0), ("hazard", 1.0), ("collect", 1.0)),
                natural=1.0,
            )
        )
        level.meta["tour"] = {"progress": 1.0, "mix": TOUR_MIX, "natural": 1.0}
        finale.append(level)
    return finale


def tour(
    curriculum: dict | None = None, count: int = 12, seed: int = 0, areas: int = 3
) -> list["Level"]:
    areas = max(0, min(areas, count))
    finale = _finale(seed, areas)
    count -= areas
    rule = make_curriculum(curriculum or {"rule": "skill_ladder"})
    rng = np.random.default_rng(seed)
    snapshots, episodes = [], 0
    while len(snapshots) < count:
        params = rule.params()
        progress = float(params.get("progress", 1.0))
        done = not params.get("skills") or episodes > TOUR_EPISODE_CAP
        while len(snapshots) < count and (done or progress >= len(snapshots) / max(1, count - 1)):
            snapshots.append(params)
        task = sample_task(params, rng)
        rule.observe(
            {
                "track": task.track,
                "skill": task.skill,
                "difficulty": task.difficulty,
                "is_success": True,
                "replay": task.replay,
                "room_done": True,
                "room_solved": True,
                "room_tries": 1,
            }
        )
        episodes += 1
    levels = []
    for params in snapshots:
        task = sample_task(params, rng)
        while task.replay and params.get("skills"):
            task = sample_task(params, rng)
        level = _task_level(task)
        level.meta["tour"] = {k: params.get(k) for k in ("progress", "mix", "natural")}
        levels.append(level)
    return levels + finale


def write_course(
    levels: list["Level"],
    slot: int,
    settings_path: "Path | None" = None,
    *,
    human: bool = False,
) -> "Path":
    if not 1 <= slot <= COURSE_SLOTS:
        msg = "--slot must be 1..9"
        raise SystemExit(msg)
    if not 1 <= len(levels) <= COURSE_ROOMS:
        msg = f"A course holds 1..12 rooms, not {len(levels)}"
        raise SystemExit(msg)
    path = settings_path or default_mod_settings_path()
    old = parse_mod_settings(path.read_bytes()) if path.exists() else {}
    changes = {f"noita_rl.room_{level.name}": level.encode() for level in levels}
    changes[f"noita_rl.course_slot_{slot}"] = ",".join(level.name for level in levels)
    if human:
        changes["noita_rl.mode"] = "human"
        changes["noita_rl.play_course"] = str(slot)
    courses = {**{k: v for k, v in old.items() if k.startswith("noita_rl.course")}, **changes}
    used = {
        name
        for k, v in courses.items()
        if k.startswith("noita_rl.course") and isinstance(v, str)
        for name in v.split(",")
    }
    stale = [
        k
        for k, v in old.items()
        if k.startswith("noita_rl.room_")
        and isinstance(v, str)
        and v.startswith("NRL1;")
        and k.removeprefix("noita_rl.room_") not in used
    ]
    if path.exists():
        path.with_suffix(".bin.bak").write_bytes(path.read_bytes())
    merged = {**old, **changes}
    for key in stale:
        merged.pop(key, None)
    write_mod_settings(path, merged)
    return path


def course_curriculum(path: "Path") -> dict | None:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    curriculum = data.get("curriculum")
    return curriculum if isinstance(curriculum, dict) else None


def print_course(levels: list["Level"], *, dry_run: bool) -> None:
    for i, level in enumerate(levels, 1):
        if "focus" in level.meta:
            focus = level.meta["focus"]
            difficulty = round(100 * level.meta["difficulty"])
            level.name = f"c{i:02d}_{focus}_d{difficulty:02d}"
        print(f"{i:2}. {describe(level)}")
        tour_info = level.meta.get("tour")
        if tour_info:
            progress = tour_info["progress"] or 0
            mix = tour_info["mix"] or 0
            natural = tour_info["natural"] or 0
            print(f"    curriculum progress {progress:.2f}, mix {mix:.2f}, natural {natural:.2f}")
        if dry_run:
            print("\n".join("    " + row for row in level.render()))
