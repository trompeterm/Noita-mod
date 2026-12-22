import os
import time
from datetime import UTC, datetime
from pathlib import Path

from noita_rl.agents.registry import resolve_checkpoint
from noita_rl.cli.evaluate_cmd import run_config
from noita_rl.cli.paths import RUNS_DIR, under_output
from noita_rl.combat import COMBAT_BUTTON_SWEEPS
from noita_rl.env_params import HeadlessEnvParams
from noita_rl.game import NoitaInstance, load_course
from noita_rl.game.channel import FileChannel
from noita_rl.game.dump import (
    DumpResult,
    dump_metrics,
    record_rollout,
    run_headless_dump,
    write_dump,
)
from noita_rl.game.fixture import self_check as packet_self_check
from noita_rl.game.resolve import resolve_game_dir
from noita_rl.journal.logger import RunLogger
from noita_rl.journal.tracking import import_run
from noita_rl.spaces import PACKET_BYTES, SENSOR_VECTOR_SIZE, AgentPacket

BUILTIN_DUMP_COURSES = ("flat", "lava", "water", "enemies")
_STATUS_EVERY_S = 10.0


def _resolve_dump_game_dir(game_dir: str | None) -> str | None:
    game = game_dir or os.environ.get("NOITA_GAME_DIR", "")
    if game:
        return game
    try:
        return str(resolve_game_dir())
    except FileNotFoundError as error:
        print(error)
        return None


def _dump_obs_run_dir(output: Path | None, out: Path | None) -> Path | None:
    if output is not None:
        run_dir = under_output(output)
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir
    if out is None:
        run_dir = RUNS_DIR / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-dump-obs"
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir
    return None


def _write_dump_logger(
    run_dir: Path,
    *,
    course: str,
    room: int,
    metrics: dict[str, float],
    status: str,
) -> None:
    logger = RunLogger(run_dir, quiet=True)
    logger.write_config(
        {
            "kind": "dump-obs",
            "course": course,
            "room": room,
            "spaces": {
                "obs_dim": SENSOR_VECTOR_SIZE,
                "action_n": len(COMBAT_BUTTON_SWEEPS),
                "packet_bytes": PACKET_BYTES,
            },
            "actions": [list(b) for b in COMBAT_BUTTON_SWEEPS],
        }
    )
    logger.metrics(0, metrics)
    logger.close(status)
    print(f"Run directory: {run_dir.resolve()}", flush=True)


def _print_dump_probes(result: DumpResult) -> None:
    if not result.probes:
        return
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


def _print_dump_check_failures(result: DumpResult) -> None:
    for row in result.records:
        if not row.checks:
            continue
        label = ""
        if row.kind == "step" and row.action is not None and row.action < len(COMBAT_BUTTON_SWEEPS):
            label = f" [{COMBAT_BUTTON_SWEEPS[row.action][0]}]"
        print(f"{row.kind}{label}: FAILED checks: {row.checks}", flush=True)


def _finish_dump_obs(result: DumpResult, failed: int, json_path: Path) -> int:
    if result.video_path is not None:
        print(f"Wrote video to {result.video_path.resolve()}", flush=True)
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
        n_combat = sum(1 for r in result.records if r.kind.startswith("combat:"))
        print(
            f"All {n_steps} button sweeps and {n_combat} combat-head checks passed "
            f"({len(COMBAT_BUTTON_SWEEPS)} buttons)",
            flush=True,
        )
    print(f"Wrote {len(result.records)} frames to {json_path}", flush=True)
    return 0


def dump_obs(  # noqa: PLR0913
    *,
    self_check: bool = False,
    game_dir: str | None = None,
    workdir: str | None = None,
    out: Path | None = None,
    output: Path | None = None,
    course: str = "flat",
    room: int = 1,
    probes: bool = False,
    video: bool = False,
    fast: bool = False,
) -> int:
    if self_check:
        errors = packet_self_check()
        if errors:
            for line in errors:
                print(line)
            return 1
        print("Packet fixture self-check OK")
        return 0
    game = _resolve_dump_game_dir(game_dir)
    if game is None:
        return 1
    work = workdir or os.environ.get("NOITA_WORKDIR", "")
    if not work:
        print("dump-obs needs --workdir (or NOITA_WORKDIR)")
        return 1

    run_dir = _dump_obs_run_dir(output, out)
    json_path = (run_dir / "dump.json") if run_dir else (out or Path("output/dump-obs.json"))
    video_path = json_path.with_name("dump.mp4") if video else None
    result = run_headless_dump(
        Path(game),
        Path(work),
        course=course,
        room=room,
        probes=probes,
        video=video_path,
        fast=fast,
    )
    failed = result.checks_failed()
    metrics = dump_metrics(result)
    write_dump(json_path, result)
    status = "FINISHED" if failed == 0 else "FAILED"
    if run_dir is not None:
        _write_dump_logger(run_dir, course=course, room=room, metrics=metrics, status=status)
    _print_dump_probes(result)
    _print_dump_check_failures(result)
    return _finish_dump_obs(result, failed, json_path)


def dump_obs_all(
    *,
    game_dir: str | None = None,
    workdir: str | None = None,
    output: Path | None = None,
    room: int = 1,
    fast: bool = False,
) -> int:
    root = (
        under_output(output)
        if output is not None
        else RUNS_DIR / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-dump-all"
    )
    root.mkdir(parents=True, exist_ok=True)
    status = 0
    for course in BUILTIN_DUMP_COURSES:
        print(f"\n=== dump-obs course={course} ===", flush=True)
        if dump_obs(
            game_dir=game_dir,
            workdir=workdir,
            output=root / course,
            course=course,
            room=room,
            video=not fast,
            fast=fast,
        ):
            status = 1
    print(f"\nArtifacts under {root.resolve()}", flush=True)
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
        f"Running on DISPLAY=:{instance.display}; "
        f"channel files in {instance.channel_dir}. Ctrl+C stops."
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
            if time.monotonic() - last > _STATUS_EVERY_S:
                print(describe_agent_packet(packet), flush=True)
                last = time.monotonic()
        print("Noita exited.")
    except KeyboardInterrupt:
        return 0
    else:
        return 1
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
    header = (
        f"frame {packet.frame}  episode {packet.episode}  "
        f"room {packet.room_index}/{packet.room_count}  attempt {packet.attempt}  "
        f"{packet.objective.name.lower()}  cmd {packet.cmd_seq}{done}"
    )
    timing = (
        f"  time {packet.steps}/{packet.max_steps} steps  reward {packet.reward:+.3f}  "
        f"return {packet.episode_return:+.3f}"
    )
    body = (
        f"  pos {packet.x:.1f},{packet.y:.1f}  vel {packet.vx:.1f},{packet.vy:.1f}  "
        f"{'ground' if packet.on_ground else 'air'}  hp {packet.hp:.2f}/{packet.max_hp:.2f}  "
        f"gold {packet.gold}  mana {packet.mana}/{packet.mana_max}"
    )
    meta = (
        f"  goal {goal}{' IN' if packet.in_goal else ''}  enemies {packet.enemies_alive}  "
        f"gold left {packet.gold_left}  slot {packet.held_slot} {packet.held_kind.name}  "
        f"keys {'+'.join(sorted(packet.buttons)) or 'none'}"
    )
    aim = f"  aim {packet.aim_x:+.2f},{packet.aim_y:+.2f}  stains {packet.stains}"
    return "\n".join([header, timing, body, meta, aim, f"  rays {rays}"])


def _record_headless_params(
    checkpoint: Path | None,
    course: str | None,
    room: int | None,
) -> HeadlessEnvParams:
    if checkpoint is None:
        return HeadlessEnvParams(
            course=course or "flat",
            room=1 if room is None else room,
            action_repeat=4,
        )
    resolved = resolve_checkpoint(checkpoint)
    config = run_config(resolved)
    headless_block = config.get("headless")
    if not isinstance(headless_block, dict):
        msg = "run config.json needs a headless section from training"
        raise TypeError(msg)
    params = HeadlessEnvParams.from_mapping(headless_block)
    if course is not None:
        params.course = course
    if room is not None:
        params.room = room
    return params


def _record_video_path(
    checkpoint: Path | None,
    course: str,
    room: int,
    seed: int,
) -> Path:
    if checkpoint is not None:
        resolved = resolve_checkpoint(checkpoint)
        run_name = resolved.parent.name if resolved.name == "latest" else resolved.name
        return under_output(f"videos/{run_name}_{course}_r{room}_s{seed}.mp4")
    return under_output(f"catalog/videos/{course}_s{seed}.mp4")


def record(  # noqa: PLR0913
    checkpoint: Path | None = None,
    *,
    game_dir: str | None = None,
    workdir: str | None = None,
    course: str | None = None,
    room: int | None = None,
    steps: int = 64,
    seed: int = 0,
    agent: str = "random",
    video: bool = False,
) -> int:
    if checkpoint is not None and agent != "random":
        print("record with --checkpoint ignores --agent", flush=True)
    try:
        game = Path(game_dir) if game_dir else resolve_game_dir()
    except FileNotFoundError as error:
        print(error)
        return 1
    work = workdir or os.environ.get("NOITA_WORKDIR", "")
    if not work:
        print("record needs --workdir (or NOITA_WORKDIR)")
        return 1
    try:
        params = _record_headless_params(checkpoint, course, room)
    except (FileNotFoundError, TypeError, ValueError) as error:
        print(error)
        return 1
    course_name = params.course if isinstance(params.course, str) else "skills"
    rollout = Path(work) / "rollout.jsonl"
    video_path = _record_video_path(checkpoint, course_name, params.room, seed) if video else None
    record_rollout(
        game,
        Path(work),
        params=params,
        steps=steps,
        seed=seed,
        agent_name=agent,
        checkpoint=checkpoint,
        video=video_path,
    )
    print(f"Wrote rollout to {rollout}")
    if video_path is not None:
        print(f"Wrote video to {video_path.resolve()}")
    return 0


def mlflow_import(*runs: Path, user: str = "") -> int:
    failed = 0
    for folder in runs:
        result = import_run(folder, user)
        print(f"{folder}: {result or 'FAILED'}")
        failed += result is None
    return 1 if failed else 0
