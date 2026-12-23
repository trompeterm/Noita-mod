import json
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from noita_rl.agents import agent_class, load_agent
from noita_rl.agents.random_agent import RandomAgent
from noita_rl.agents.registry import resolve_checkpoint
from noita_rl.cli.evaluate_cmd import run_config
from noita_rl.cli.paths import RunKind, new_run, under_output
from noita_rl.env_params import HeadlessEnvParams
from noita_rl.game import NoitaInstance
from noita_rl.game.channel import RESTART, FileChannel
from noita_rl.game.dump import DumpResult, dump_metrics, run_headless_dump, write_dump
from noita_rl.game.fixture import self_check as packet_self_check
from noita_rl.game.headless import HeadlessGame
from noita_rl.game.resolve import resolve_game_dir
from noita_rl.game.session import open_headless
from noita_rl.game.step import StepCommand
from noita_rl.game.x11_video import X11Recorder
from noita_rl.journal.logger import RunLogger
from noita_rl.journal.tracking import import_run
from noita_rl.spaces import PACKET_BYTES, SENSOR_VECTOR_SIZE, AgentPacket

if TYPE_CHECKING:
    import gymnasium as gym

    from noita_rl.agents.base import Agent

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
        run_dir = new_run(RunKind.DUMP_OBS, "mines")
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir
    return None


def _write_dump_logger(
    run_dir: Path,
    metrics: dict[str, float],
    status: str,
) -> None:
    logger = RunLogger(run_dir, quiet=True)
    logger.write_config(
        {
            "kind": RunKind.DUMP_OBS,
            "world": "mines",
            "spaces": {
                "obs_dim": SENSOR_VECTOR_SIZE,
                "packet_bytes": PACKET_BYTES,
            },
        }
    )
    logger.metrics(0, metrics)
    logger.close(status)
    print(f"Run directory: {run_dir.resolve()}", flush=True)


def _print_dump_check_failures(result: DumpResult) -> None:
    for row in result.records:
        if not row.checks:
            continue
        print(f"{row.kind}: FAILED checks: {row.checks}", flush=True)


def _finish_dump_obs(result: DumpResult, failed: int, json_path: Path) -> int:
    if result.records:
        packet = result.records[0].packet
        print(
            f"spawn x={packet.x:.1f} y={packet.y:.1f} depth={packet.depth} "
            f"biome_id={packet.biome_id} fly={packet.fly:.2f} air={packet.air:.2f} "
            f"mana={packet.mana:.0f}/{packet.mana_max:.0f} stains={packet.stains} "
            f"max_steps={packet.max_steps} reason={packet.reason.name.lower()}",
            flush=True,
        )
        last = result.records[-1]
        print(
            f"{last.kind} x={last.packet.x:.1f} y={last.packet.y:.1f} "
            f"mana={last.packet.mana:.0f}/{last.packet.mana_max:.0f}",
            flush=True,
        )
    if result.video_path is not None:
        print(f"Wrote video to {result.video_path.resolve()}", flush=True)
    if failed:
        print(f"dump-obs: {failed} spawn checks failed", flush=True)
        return 1
    print(f"Wrote {len(result.records)} spawn frames to {json_path}", flush=True)
    return 0


def dump_obs(
    *,
    self_check: bool = False,
    game_dir: str | None = None,
    workdir: str | None = None,
    out: Path | None = None,
    output: Path | None = None,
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
    if run_dir is not None:
        json_path = run_dir / "dump.json"
    elif out is not None:
        json_path = under_output(out)
        json_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        msg = "dump-obs needs --output or --out"
        raise ValueError(msg)
    video_path = json_path.with_name("dump.mp4") if video else None
    result = run_headless_dump(
        Path(game),
        Path(work),
        video=video_path,
        fast=fast,
    )
    failed = result.checks_failed()
    metrics = dump_metrics(result)
    write_dump(json_path, result)
    status = "FINISHED" if failed == 0 else "FAILED"
    if run_dir is not None:
        _write_dump_logger(run_dir, metrics, status)
    _print_dump_check_failures(result)
    return _finish_dump_obs(result, failed, json_path)


def headless(
    *,
    game_dir: Path,
    workdir: Path,
    render_threads: int = 2,
) -> int:
    instance = NoitaInstance(
        game_dir,
        workdir,
        render_threads=render_threads,
        overlay=True,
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
            packet = channel.act(StepCommand(repeat=4))
            if packet.terminal:
                packet = channel.act(StepCommand(repeat=1), RESTART)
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
        f"  pos {packet.x:.1f},{packet.y:.1f}  depth {packet.depth}  "
        f"vel {packet.vx:.1f},{packet.vy:.1f}  "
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


def _record_headless_params(checkpoint: Path | None) -> HeadlessEnvParams:
    if checkpoint is None:
        return HeadlessEnvParams(action_repeat=4)
    resolved = resolve_checkpoint(checkpoint)
    config = run_config(resolved)
    headless_block = config.get("headless")
    if not isinstance(headless_block, dict):
        msg = "run config.json needs a headless section from training"
        raise TypeError(msg)
    return HeadlessEnvParams.from_mapping(headless_block)


def _record_policy(env: "gym.Env", checkpoint: Path | None, agent: str, seed: int) -> "Agent":
    obs_space = env.observation_space
    act_space = env.action_space
    if checkpoint is not None:
        return load_agent(checkpoint, obs_space, act_space)
    if agent == "random":
        return RandomAgent(obs_space, act_space, seed=seed)
    return agent_class(agent)(obs_space, act_space, {}, seed)


def _write_rollout(
    env: "gym.Env",
    policy: "Agent",
    *,
    out: Path,
    steps: int,
    seed: int,
    video: Path | None,
) -> None:
    recorder: X11Recorder | None = None
    rows: list[dict[str, object]] = []
    try:
        obs, _info = env.reset(seed=seed)
        if video is not None:
            game_obj = env.unwrapped.game
            if not isinstance(game_obj, HeadlessGame):
                msg = "video recording needs a headless Noita instance"
                raise TypeError(msg)
            display, width, height = game_obj.capture
            recorder = X11Recorder(display, width, height, video)
            recorder.start()
        for _ in range(steps):
            action = policy.act(obs, explore=True)
            next_obs, reward, term, trunc, _info = env.step(action)
            act_row = action.tolist() if isinstance(action, np.ndarray) else int(action)
            rows.append(
                {
                    "obs": obs.tolist(),
                    "action": act_row,
                    "reward": float(reward),
                    "done": bool(term or trunc),
                }
            )
            obs = next_obs
            if term or trunc:
                obs, _info = env.reset()
        out.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    finally:
        if recorder is not None:
            recorder.stop()
        env.close()


def record(
    checkpoint: Path | None = None,
    *,
    game_dir: str | None = None,
    workdir: str | None = None,
    steps: int = 64,
    seed: int = 0,
    agent: str = "random",
    video: bool = False,
    output: Path | None = None,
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
        params = _record_headless_params(checkpoint)
    except (FileNotFoundError, TypeError, ValueError) as error:
        print(error)
        return 1
    if video:
        params.overlay = True
    run_dir = under_output(output) if output is not None else new_run(RunKind.RECORD, "mines")
    run_dir.mkdir(parents=True, exist_ok=True)
    rollout = run_dir / "rollout.jsonl"
    video_path = (run_dir / "record.mp4") if video else None
    env = open_headless(game, Path(work), params)
    policy = _record_policy(env, checkpoint, agent, seed)
    (run_dir / "config.json").write_text(
        json.dumps(
            {
                "kind": RunKind.RECORD,
                "agent": policy.name,
                "world": "mines",
                "seed": seed,
                "steps": steps,
                "checkpoint": str(checkpoint) if checkpoint else None,
                "headless": params.to_dict(),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _write_rollout(env, policy, out=rollout, steps=steps, seed=seed, video=video_path)
    print(f"Run directory: {run_dir.resolve()}", flush=True)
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
