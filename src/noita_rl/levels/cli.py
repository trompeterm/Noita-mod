"""`noita-rl level ...`: look at, save, convert and check levels.

    noita-rl level skills                                   # what each skill teaches
    noita-rl level show jump 0.5 --count 3                  # generated levels as text
    noita-rl level show hazard 0.8 --mix 0.5 --mix-skills jump=0.9,collect=0.6 --natural 0.7
    noita-rl level save fly 0.6 --count 5 --out rooms/levels/generated
    noita-rl level convert rooms/editor/slot-1.json --out rooms/levels   # editor room -> level JSON
    noita-rl level check rooms/levels/*.json               # playable? reachable?
    noita-rl level library                                  # rooms/library.toml: what it holds
    noita-rl level course --human                           # play the curriculum yourself (below)

Playing levels yourself: `level course` writes up to 12 levels into a course slot of your
Noita mod settings (Noita must be closed). With --human the next new game plays them in
Human mode. By default it is a tour of the skill_ladder curriculum: the levels it would
give an agent that passes everything, from the first one to the last.

Text legend: P spawn, G goal, E enemy, $ gold, o other entity; terrain characters come
from each level's legend (. air, = steel, # rock, ^ lava, ! acid, % sludge, H dense rock).
"""

from __future__ import annotations

import argparse
from pathlib import Path


def _mix(text: str) -> tuple[tuple[str, float], ...]:
    pairs = []
    for item in filter(None, (text or "").split(",")):
        name, _, value = item.partition("=")
        pairs.append((name.strip(), float(value) if value else 1.0))
    return tuple(pairs)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="level_command", required=True)
    sub.add_parser("skills", help="List the skills and what their levels teach")
    for name, text in (("show", "Print generated levels"), ("save", "Write generated levels as JSON")):
        p = sub.add_parser(name, help=text)
        p.add_argument("skill")
        p.add_argument("difficulty", type=float)
        p.add_argument("--seed", type=int, default=0)
        p.add_argument("--count", type=int, default=1, help="Levels with consecutive seeds")
        p.add_argument("--mix", type=float, default=0.0)
        p.add_argument("--mix-skills", default="", help="name=difficulty,... skills that may be mixed in")
        p.add_argument("--natural", type=float, default=0.0)
        p.add_argument("--library", type=float, default=0.0, help="Chance to use a hand-built room")
        if name == "save":
            p.add_argument("--out", type=Path, required=True, help="Directory for <name>.json files")
    convert = sub.add_parser("convert", help="Editor rooms (sync-rooms JSON or NRE2) to level JSON files")
    convert.add_argument("files", nargs="+", type=Path)
    convert.add_argument("--out", type=Path, required=True)
    check = sub.add_parser("check", help="Check level files: playable by the mod, everything reachable")
    check.add_argument("files", nargs="+", type=Path)
    library = sub.add_parser("library", help="Show the hand-built room library")
    library.add_argument("--manifest", type=Path, default=None)
    course = sub.add_parser("course", help="Put levels in a Noita course slot to play them yourself")
    what = course.add_mutually_exclusive_group()
    what.add_argument("--tour", action="store_true", help="The curriculum from start to end (default)")
    what.add_argument("--skills", default="", help="Comma-separated skills, each at every --difficulties")
    what.add_argument("--files", nargs="+", type=Path, help="Level JSON files (or editor room files)")
    course.add_argument("--config", type=Path, help="Training config whose [curriculum] the tour follows "
                        "(default: skill_ladder with its defaults)")
    course.add_argument("--difficulties", default="0.2,0.6,1.0", help="For --skills")
    course.add_argument("--mix", type=float, default=0.0, help="For --skills")
    course.add_argument("--natural", type=float, default=0.0, help="For --skills")
    course.add_argument("--count", type=int, default=12, help="Levels in the tour (at most 12)")
    course.add_argument("--areas", type=int, default=3,
                        help="The tour ends with this many real-Mines levels (difficulty 0.9 to 1.0)")
    course.add_argument("--seed", type=int, default=0)
    course.add_argument("--slot", type=int, default=9, help="Course slot 1..9 to (over)write")
    course.add_argument("--human", action="store_true", help="Also set Mode to Human and Course to play to the slot")
    course.add_argument("--settings", type=Path, help="mod_settings.bin (default: your Noita save00)")
    course.add_argument("--dry-run", action="store_true", help="Show the levels, write nothing")


def _levels(args: argparse.Namespace):
    from noita_rl.levels.compose import LevelTask, make_level

    for i in range(args.count):
        yield make_level(LevelTask(args.skill, args.difficulty, args.seed + i, mix=args.mix,
                                   mix_skills=_mix(args.mix_skills), natural=args.natural, library=args.library))


def tour(curriculum: dict | None = None, count: int = 12, seed: int = 0, areas: int = 3) -> list:
    """Levels along a curriculum: run it with a learner that passes every level, note its
    settings at evenly spaced points of progress, and make one level from each. The last
    `areas` levels are the curriculum's end: difficulty 0.9 to 1.0, pieces of the real Mines
    (with Noita installed; generated caves otherwise)."""
    import numpy as np

    from noita_rl.curriculum import make_curriculum, make_task_room, sample_task
    from noita_rl.levels.compose import LevelTask, make_level

    areas = max(0, min(areas, count))
    finale = []
    for i in range(areas):
        d = round(0.9 + 0.1 * (i + 1) / areas, 4) if areas > 1 else 1.0
        d = 0.9 if i == 0 else d
        skill = ("descend", "collect", "evade")[i % 3]
        level = make_level(LevelTask(skill, d, seed + i, mix=0.6, mix_skills=(("jump", 1.0), ("fly", 1.0),
                                                                              ("hazard", 1.0), ("collect", 1.0)),
                                     natural=1.0))
        level.meta["tour"] = {"progress": 1.0, "mix": 0.6, "natural": 1.0}
        finale.append(level)
    count -= areas

    rule = make_curriculum(curriculum or {"rule": "skill_ladder"})
    rng = np.random.default_rng(seed)
    snapshots, episodes = [], 0
    while len(snapshots) < count:
        params = rule.params()
        progress = float(params.get("progress", 1.0))
        done = not params.get("skills") or episodes > 100_000
        while len(snapshots) < count and (done or progress >= len(snapshots) / max(1, count - 1)):
            snapshots.append(params)
        task = sample_task(params, rng)
        rule.observe({"track": task.track, "skill": task.skill, "difficulty": task.difficulty,
                      "is_success": True, "replay": task.replay,
                      "room_done": True, "room_solved": True, "room_tries": 1})
        episodes += 1
    levels = []
    for params in snapshots:
        task = sample_task(params, rng)
        while task.replay and params.get("skills"):  # show the skill being taught at that point
            task = sample_task(params, rng)
        level = make_task_room(task)
        if not hasattr(level, "meta"):
            raise SystemExit("The tour needs a skills-track curriculum (track = \"skills\" or skill_ladder)")
        level.meta["tour"] = {k: params.get(k) for k in ("progress", "mix", "natural")}
        levels.append(level)
    return levels + finale


def write_course(levels: list, slot: int, settings_path: Path | None = None, human: bool = False) -> Path:
    """Store levels as course slot `slot` in Noita's mod settings, keeping everything else.
    Generated levels from earlier runs that no course uses any more are removed."""
    from noita_rl.modsettings import (
        default_mod_settings_path,
        parse_mod_settings,
        update_mod_settings,
    )

    if not 1 <= slot <= 9:
        raise SystemExit("--slot must be 1..9")
    if not 1 <= len(levels) <= 12:
        raise SystemExit(f"A course holds 1..12 rooms, not {len(levels)}")
    path = settings_path or default_mod_settings_path()
    old = parse_mod_settings(path.read_bytes()) if path.exists() else {}
    changes = {f"noita_rl.room_{level.name}": level.encode() for level in levels}
    changes[f"noita_rl.course_slot_{slot}"] = ",".join(level.name for level in levels)
    if human:
        changes["noita_rl.mode"] = "human"
        changes["noita_rl.play_course"] = str(slot)
    courses = {**{k: v for k, v in old.items() if k.startswith("noita_rl.course")}, **changes}
    used = {name for k, v in courses.items() if k.startswith("noita_rl.course") and isinstance(v, str)
            for name in v.split(",")}
    stale = [k for k, v in old.items() if k.startswith("noita_rl.room_") and isinstance(v, str)
             and v.startswith("NRL1;") and k.removeprefix("noita_rl.room_") not in used]
    if path.exists():
        path.with_suffix(".bin.bak").write_bytes(path.read_bytes())
    update_mod_settings(path, changes, remove=stale)
    return path


def run(args: argparse.Namespace) -> int:
    from noita_rl.levels.compose import describe
    from noita_rl.levels.level import editor_rooms
    from noita_rl.levels.reach import check

    command = args.level_command
    if command == "skills":
        from noita_rl.levels.skills import SKILLS

        for skill in SKILLS.values():
            extra = f" (needs actions: {', '.join(skill.actions)})" if skill.actions else ""
            print(f"{skill.name:8} {skill.objective:13} {skill.description}{extra}")
        return 0
    if command == "show":
        for level in _levels(args):
            print(describe(level))
            print("\n".join(level.render()))
            print()
        return 0
    if command == "save":
        for level in _levels(args):
            print(level.save(args.out / f"{level.name}.json"))
        return 0
    if command == "convert":
        for path in args.files:
            for level in editor_rooms(path):
                print(f"{path} -> {level.save(args.out / f'{level.name}.json')}")
        return 0
    if command == "check":
        bad = 0
        for path in args.files:
            for level in editor_rooms(path):
                issue = level.problem()
                reach = check(level) if issue is None else None
                status = issue or ("ok" if reach.ok else "unreachable: " + ", ".join(reach.unmet))
                bad += status != "ok"
                print(f"{path} {level.name}: {status}")
        return 1 if bad else 0
    if command == "library":
        from noita_rl.levels.library import MANIFEST, load_library

        manifest = args.manifest or MANIFEST
        library = load_library(str(manifest))
        print(f"{manifest}: {len(library.entries)} rooms, skills {library.skills()}")
        for entry in library.entries:
            reach = check(entry.level)
            print(f"  {entry.name:24} {','.join(entry.skills):20} d {entry.difficulty:.2f} "
                  f"{'segment ' if entry.segment else ''}{'ok' if reach.ok else 'UNREACHABLE ' + ','.join(reach.unmet)}")
        for name in library.missing:
            print(f"  {name:24} MISSING: no rooms/levels/{name}.json, rooms/room-{name}.json or editor room")
        return 1 if library.missing else 0
    if command == "course":
        return _course(args)
    raise SystemExit(f"Unknown level command {command}")


def _course(args: argparse.Namespace) -> int:
    from noita_rl.levels.compose import LevelTask, describe, make_level
    from noita_rl.levels.level import editor_rooms

    if args.files:
        levels = [level for path in args.files for level in editor_rooms(path)]
        for level in levels:
            issue = level.problem()
            if issue:
                raise SystemExit(f"{level.name}: {issue}")
    elif args.skills:
        difficulties = [float(d) for d in args.difficulties.split(",")]
        skills = [s.strip() for s in args.skills.split(",") if s.strip()]
        levels = []
        for d in difficulties:  # easiest first
            for i, skill in enumerate(skills):
                others = tuple((s, d) for s in skills if s != skill)
                levels.append(make_level(LevelTask(skill, d, args.seed + i, mix=args.mix, mix_skills=others,
                                                   natural=args.natural)))
    else:
        curriculum = None
        if args.config:
            from noita_rl.training.config import ExperimentConfig

            curriculum = ExperimentConfig.from_toml(args.config).curriculum
        levels = tour(curriculum, min(args.count, 12), args.seed, args.areas)
    if len(levels) > 12:
        raise SystemExit(f"{len(levels)} levels: a course holds at most 12 (fewer skills or difficulties)")
    for i, level in enumerate(levels, 1):
        if "focus" in level.meta:  # short, readable names for the HUD: c03_hazard_d40
            level.name = f"c{i:02d}_{level.meta['focus']}_d{round(100 * level.meta['difficulty']):02d}"
        print(f"{i:2}. {describe(level)}")
        tour_info = level.meta.get("tour")
        if tour_info:
            print(f"    curriculum progress {tour_info['progress'] or 0:.2f}, mix {tour_info['mix'] or 0:.2f}, "
                  f"natural {tour_info['natural'] or 0:.2f}")
        if args.dry_run:
            print("\n".join("    " + row for row in level.render()))
    if args.dry_run:
        return 0
    path = write_course(levels, args.slot, args.settings, args.human)
    print(f"\nWrote course slot {args.slot} ({len(levels)} levels) to {path} (backup: {path.name}.bak).")
    if args.human:
        print("Start a new game: Mode is Human and Course to play is that slot.")
    else:
        print(f"In Mod settings set Mode to Human and Course to play to slot {args.slot}, then start a new game.")
    print("Noita must be closed while this runs: it rewrites the file when it exits.")
    return 0
