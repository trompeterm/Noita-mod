import os
import time
from datetime import datetime
from pathlib import Path

from noita_rl.cli.paths import RUNS_DIR, under_output
from noita_rl.game import NoitaInstance, load_course
from noita_rl.game.channel import FileChannel
from noita_rl.game.dump import dump_metrics, record_rollout, run_headless_dump, write_dump
from noita_rl.game.fixture import self_check as packet_self_check
from noita_rl.game.resolve import resolve_game_dir
from noita_rl.journal.logger import RunLogger
from noita_rl.journal.tracking import import_run
from noita_rl.spaces import LEGAL_BUTTON_SWEEPS, PACKET_BYTES, SENSOR_VECTOR_SIZE, AgentPacket

BUILTIN_DUMP_COURSES = ("flat", "lava", "water", "enemies")


def dump_obs(
    *,
    self_check: bool = False,
    game_dir: str | None = None,
    workdir: str | None = None,
    out: Path | None = None,
    output: Path | None = None,
    course: str = "flat",
    room: int = 1,
    probes: bool = False,
) -> int:
    if self_check:
        errors = packet_self_check()
        if errors:
            for line in errors:
                print(line)
            return 1
        print("Packet fixture self-check OK")
        return 0
    game = game_dir or os.environ.get("NOITA_GAME_DIR", "")
    work = workdir or os.environ.get("NOITA_WORKDIR", "")
    if not game:
        try:
            game = str(resolve_game_dir())
        except FileNotFoundError as error:
            print(error)
            return 1
    if not work:
        print("dump-obs needs --workdir (or NOITA_WORKDIR)")
        return 1

    result = run_headless_dump(Path(game), Path(work), course=course, room=room, probes=probes)
    failed = result.checks_failed()
    metrics = dump_metrics(result)

    run_dir: Path | None = None
    if output is not None:
        run_dir = under_output(output)
        run_dir.mkdir(parents=True, exist_ok=True)
    elif out is None:
        run_dir = RUNS_DIR / f"{datetime.now():%Y%m%d-%H%M%S}-dump-obs"
        run_dir.mkdir(parents=True, exist_ok=True)

    json_path = (run_dir / "dump.json") if run_dir else (out or Path("output/dump-obs.json"))
    write_dump(json_path, result)

    status = "FINISHED" if failed == 0 else "FAILED"
    if run_dir is not None:
        logger = RunLogger(run_dir, quiet=True)
        logger.write_config(
            {
                "kind": "dump-obs",
                "course": course,
                "room": room,
                "spaces": {
                    "obs_dim": SENSOR_VECTOR_SIZE,
                    "action_n": len(LEGAL_BUTTON_SWEEPS),
                    "packet_bytes": PACKET_BYTES,
                },
                "actions": [list(b) for b in LEGAL_BUTTON_SWEEPS],
            }
        )
        logger.metrics(0, metrics)
        logger.close(status)
        print(f"Run directory: {run_dir.resolve()}", flush=True)

    if result.probes:
        print("Reward probes:", flush=True)
        for trace in result.probes:
            print(
                f"  {trace.name:<12} {trace.reason:<12} return {trace.episode_return:+.3f} "
                f"length {trace.length}  {trace.game_seconds:.1f}s  "
                f"pos {trace.x:.0f},{trace.y:.0f}  hp {trace.hp:.2f} gold {trace.gold} "
                f"enemies {trace.enemies_alive}",
                flush=True,
            )
    if result.probe_findings:
        for finding in result.probe_findings:
            mark = "YES" if finding.held else "NO"
            print(f"  {finding.name}: {mark}  {finding.detail}", flush=True)
    if result.probe_checks:
        for line in result.probe_checks:
            print(f"probe note: {line}", flush=True)
    for row in result.records:
        if row.checks:
            label = ""
            if (
                row.kind == "step"
                and row.action is not None
                and row.action < len(LEGAL_BUTTON_SWEEPS)
            ):
                label = f" [{LEGAL_BUTTON_SWEEPS[row.action][0]}]"
            print(f"{row.kind}{label}: FAILED checks: {row.checks}", flush=True)
    if failed:
        if result.probes is not None:
            print(f"dump-obs: {failed} probe/reset checks failed", flush=True)
        else:
            steps = sum(1 for r in result.records if r.kind == "step")
            bad = sum(1 for r in result.records if r.kind == "step" and r.checks)
            print(
                f"dump-obs: {bad}/{steps} button sweeps failed ({failed} total check rows)",
                flush=True,
            )
        return 1
    if result.probes is None:
        n_steps = sum(1 for r in result.records if r.kind == "step")
        print(
            f"All {n_steps} legal button sweeps passed ({len(LEGAL_BUTTON_SWEEPS)} buttons)",
            flush=True,
        )
    print(f"Wrote {len(result.records)} frames to {json_path}", flush=True)
    return 0


def dump_obs_all(
    *,
    game_dir: str | None = None,
    workdir: str | None = None,
    output: Path | None = None,
    room: int = 1,
) -> int:
    status = 0
    for course in BUILTIN_DUMP_COURSES:
        print(f"\n=== dump-obs course={course} ===", flush=True)
        course_out = (under_output(output) / course) if output is not None else None
        if dump_obs(
            game_dir=game_dir,
            workdir=workdir,
            output=course_out,
            course=course,
            room=room,
        ):
            status = 1
    if status:
        print("\ndump-obs-all: one or more courses failed", flush=True)
    else:
        print(f"\ndump-obs-all: all {len(BUILTIN_DUMP_COURSES)} courses passed", flush=True)
    return status


def headless(
    *,
    game_dir: Path,
    workdir: Path,
    course: str = "flat,step",
    render_threads: int = 2,
) -> int:
    instance = NoitaInstance(
        game_dir,
        workdir,
        load_course(course),
        overlay=True,
        render_threads=render_threads,
    )
    instance.start()
    print(
        f"Running on DISPLAY=:{instance.display}; channel files in {instance.channel_dir}. Ctrl+C stops."
    )
    try:
        channel = FileChannel(instance.channel_dir)
        packet = channel.sync(180)
        print(describe_agent_packet(packet), flush=True)
        last = time.monotonic()
        while instance.running():
            packet = channel.act(0, repeat=4)
            if packet.terminal:
                packet = channel.act(0, command=0)
            if time.monotonic() - last > 10:
                print(describe_agent_packet(packet), flush=True)
                last = time.monotonic()
        print("Noita exited.")
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        instance.close()


def describe_agent_packet(packet: AgentPacket) -> str:
    done = f"  DONE ({packet.reason.name.lower()})" if packet.terminal else ""
    goal = (
        f"{packet.goal_dist:.0f} px ({packet.goal_dx:+.0f},{packet.goal_dy:+.0f})"
        if packet.has_goal
        else "none"
    )
    rays = " ".join(f"{d:.0f}" for d in packet.rays)
    return "\n".join(
        [
            f"frame {packet.frame}  episode {packet.episode}  room {packet.room_index}/{packet.room_count}"
            f"  attempt {packet.attempt}  {packet.objective.name.lower()}  cmd {packet.cmd_seq}{done}",
            f"  time {packet.steps}/{packet.max_steps} steps  reward {packet.reward:+.3f}"
            f"  return {packet.episode_return:+.3f}",
            f"  pos {packet.x:.1f},{packet.y:.1f}  vel {packet.vx:.1f},{packet.vy:.1f}"
            f"  {'ground' if packet.on_ground else 'air'}  hp {packet.hp:.2f}/{packet.max_hp:.2f}"
            f"  gold {packet.gold}  mana {packet.mana}/{packet.mana_max}",
            f"  goal {goal}{' IN' if packet.in_goal else ''}  enemies {packet.enemies_alive}"
            f"  gold left {packet.gold_left}  slot {packet.held_slot} {packet.held_kind.name}"
            f"  keys {'+'.join(sorted(packet.buttons)) or 'none'}",
            f"  aim {packet.aim_x:+.2f},{packet.aim_y:+.2f}  stains {packet.stains}",
            f"  rays {rays}",
        ]
    )


def record(
    *,
    game_dir: str | None = None,
    workdir: str | None = None,
    course: str = "flat",
    room: int = 1,
    steps: int = 64,
    seed: int = 0,
    agent: str = "random",
) -> int:
    try:
        game = Path(game_dir) if game_dir else resolve_game_dir()
    except FileNotFoundError as error:
        print(error)
        return 1
    work = workdir or os.environ.get("NOITA_WORKDIR", "")
    if not work:
        print("record needs --workdir (or NOITA_WORKDIR)")
        return 1
    path = record_rollout(
        game, Path(work), course=course, room=room, steps=steps, seed=seed, agent_name=agent
    )
    print(f"Wrote rollout to {path}")
    return 0


def mlflow_import(*runs: Path, user: str = "") -> int:
    failed = 0
    for folder in runs:
        result = import_run(folder, user)
        print(f"{folder}: {result or 'FAILED'}")
        failed += result is None
    return 1 if failed else 0
