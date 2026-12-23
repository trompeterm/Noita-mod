from pathlib import Path

from cyclopts import App

from noita_rl.levels.cli import (
    COURSE_ROOMS,
    course_curriculum,
    generated_levels,
    print_course,
    tour,
    write_course,
)
from noita_rl.levels.compose import LevelTask, describe, make_level
from noita_rl.levels.level import editor_rooms
from noita_rl.levels.library import MANIFEST, load_library
from noita_rl.levels.reach import check
from noita_rl.levels.skills import SKILLS

level_app = App(name="level", help="Generate, check, and play skill levels")


@level_app.command(help="List the skills and what their levels teach.")
def skills() -> int:
    for skill in SKILLS.values():
        extra = f" (needs actions: {', '.join(skill.actions)})" if skill.actions else ""
        print(f"{skill.name:8} {skill.objective:13} {skill.description}{extra}")
    return 0


@level_app.command(help="Print generated levels.")
def show(
    skill: str,
    difficulty: float,
    *,
    seed: int = 0,
    count: int = 1,
    mix: float = 0.0,
    mix_skills: str = "",
    natural: float = 0.0,
    library: float = 0.0,
) -> int:
    for level in generated_levels(
        skill,
        difficulty,
        seed=seed,
        count=count,
        mix=mix,
        mix_text=mix_skills,
        natural=natural,
        library=library,
    ):
        print(describe(level))
        print("\n".join(level.render()))
        print()
    return 0


@level_app.command(help="Write generated levels as JSON.")
def save(
    skill: str,
    difficulty: float,
    out: Path,
    *,
    seed: int = 0,
    count: int = 1,
    mix: float = 0.0,
    mix_skills: str = "",
    natural: float = 0.0,
    library: float = 0.0,
) -> int:
    for level in generated_levels(
        skill,
        difficulty,
        seed=seed,
        count=count,
        mix=mix,
        mix_text=mix_skills,
        natural=natural,
        library=library,
    ):
        print(level.save(out / f"{level.name}.json"))
    return 0


@level_app.command(help="Convert editor rooms or NRE blueprints to level JSON files.")
def convert(*files: Path, out: Path) -> int:
    for path in files:
        for level in editor_rooms(path):
            print(f"{path} -> {level.save(out / f'{level.name}.json')}")
    return 0


@level_app.command(name="check", help="Check that level files are playable and reachable.")
def check_levels(*files: Path) -> int:
    bad = 0
    for path in files:
        for level in editor_rooms(path):
            issue = level.problem()
            reach = check(level) if issue is None else None
            status = issue or ("ok" if reach.ok else "unreachable: " + ", ".join(reach.unmet))
            bad += status != "ok"
            print(f"{path} {level.name}: {status}")
    return 1 if bad else 0


@level_app.command(name="library", help="Show the hand-built room library.")
def library_cmd(manifest: Path | None = None) -> int:
    path = manifest or MANIFEST
    library = load_library(str(path))
    print(f"{path}: {len(library.entries)} rooms, skills {library.skills()}")
    for entry in library.entries:
        reach = check(entry.level)
        mark = "segment " if entry.segment else ""
        status = "ok" if reach.ok else "UNREACHABLE " + ",".join(reach.unmet)
        print(
            f"  {entry.name:24} {','.join(entry.skills):20} d {entry.difficulty:.2f} {mark}{status}"
        )
    for name in library.missing:
        print(
            f"  {name:24} MISSING: no game/rooms/levels/{name}.json, "
            f"game/rooms/room-{name}.json or editor room"
        )
    return 1 if library.missing else 0


@level_app.command(help="Put levels in a Noita course slot to play them yourself.")
def course(
    *,
    skills: str = "",
    files: list[Path] | None = None,
    config: Path | None = None,
    difficulties: str = "0.2,0.6,1.0",
    mix: float = 0.0,
    natural: float = 0.0,
    count: int = 12,
    areas: int = 3,
    seed: int = 0,
    slot: int = 9,
    human: bool = False,
    settings: Path | None = None,
    dry_run: bool = False,
) -> int:
    if files:
        levels = [level for path in files for level in editor_rooms(path)]
        for level in levels:
            issue = level.problem()
            if issue:
                msg = f"{level.name}: {issue}"
                raise SystemExit(msg)
    elif skills:
        diffs = [float(d) for d in difficulties.split(",")]
        names = [s.strip() for s in skills.split(",") if s.strip()]
        levels = []
        for d in diffs:
            for i, skill in enumerate(names):
                others = tuple((s, d) for s in names if s != skill)
                levels.append(
                    make_level(
                        LevelTask(skill, d, seed + i, mix=mix, mix_skills=others, natural=natural)
                    )
                )
    else:
        curriculum = course_curriculum(config) if config else None
        levels = tour(curriculum, min(count, COURSE_ROOMS), seed, areas)
    if len(levels) > COURSE_ROOMS:
        msg = f"{len(levels)} levels: a course holds at most 12 (fewer skills or difficulties)"
        raise SystemExit(msg)
    print_course(levels, dry_run=dry_run)
    if dry_run:
        return 0
    path = write_course(levels, slot, settings, human=human)
    print(f"\nWrote course slot {slot} ({len(levels)} levels) to {path} (backup: {path.name}.bak).")
    if human:
        print("Start a new game: Mode is Human and Course to play is that slot.")
    else:
        print(
            f"In Mod settings set Mode to Human and Course to play to slot {slot}, "
            "then start a new game."
        )
    print("Noita must be closed while this runs: it rewrites the file when it exits.")
    return 0
