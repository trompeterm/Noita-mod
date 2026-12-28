from datetime import UTC, datetime
from pathlib import Path

from noita_rl.agents import load_agent
from noita_rl.agents.registry import resolve_checkpoint
from noita_rl.benchmark import (
    ACTION_MODES,
    format_table,
    play,
    score,
    scripted_policies,
    suite,
    suite_blueprints,
    suite_hash,
    summarize,
    write_results,
)
from noita_rl.cli.evaluate_cmd import run_config as _run_config
from noita_rl.env import CourseEnv
from noita_rl.env_params import HeadlessEnvParams
from noita_rl.game.headless import HeadlessGame
from noita_rl.game.headless_instance import NoitaInstance
from noita_rl.game.session import gpu_device, resolve_gpu, resolve_headless_paths
from noita_rl.world import (
    WORLD_SUITES,
    WorldEnv,
    format_world,
    play_world,
    summarize_world,
    world_baselines,
    world_suite,
    world_suite_hash,
)


def _open_course(
    game_dir: Path, workdir: Path, rooms: list[str], params: HeadlessEnvParams
) -> CourseEnv:
    instance = NoitaInstance(
        game_dir,
        workdir / "bench",
        rooms,
        render_threads=params.render_threads,
        overlay=params.overlay,
        world=params.world,
        gpu="" if params.fast else gpu_device(resolve_gpu(params), 0),
        fast=params.fast,
    )
    return CourseEnv(HeadlessGame(instance), action_repeat=params.action_repeat)


def _open_world(game_dir: Path, workdir: Path, seconds: int, params: HeadlessEnvParams) -> WorldEnv:
    instance = NoitaInstance(
        game_dir,
        workdir / "world",
        ["flat"],
        render_threads=params.render_threads,
        overlay=params.overlay,
        world="benchmark",
        gpu="" if params.fast else gpu_device(resolve_gpu(params), 0),
        fast=params.fast,
    )
    instance.world_frames = seconds * 60
    return WorldEnv(HeadlessGame(instance), seconds=seconds, action_repeat=params.action_repeat)


def benchmark(
    checkpoint: Path | None = None,
    *,
    suite_name: str = "movement_v1",
    episodes: int | None = None,
    scripted: str | None = None,
    actions: str = "both",
    action_repeat: int | None = None,
    game_dir: str | None = None,
    workdir: str | None = None,
    output: Path | None = None,
) -> int:
    if (checkpoint is None) == (not scripted):
        print("Give a checkpoint to score, or --scripted (not both)")
        return 1
    resolved = resolve_checkpoint(checkpoint) if checkpoint is not None else None
    config = _run_config(resolved) if resolved is not None else {}
    params = HeadlessEnvParams.from_mapping(
        config.get("headless") if isinstance(config.get("headless"), dict) else None
    )
    if action_repeat is not None:
        params.action_repeat = action_repeat
    game, work = resolve_headless_paths(game_dir, workdir)
    if suite_name in WORLD_SUITES:
        return _run_world(
            suite_name=suite_name,
            checkpoint=resolved,
            scripted=scripted,
            actions=actions,
            episodes=episodes,
            params=params,
            game=game,
            work=work,
            output=output,
        )
    rooms = suite(suite_name)
    env = _open_course(game, work, suite_blueprints(suite_name), params)
    tries = episodes or 3
    results: dict = {
        "suite": suite_name,
        "suite_hash": suite_hash(rooms),
        "episodes_per_room": tries,
        "action_repeat": params.action_repeat,
        "checkpoint": str(resolved) if resolved else None,
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "policies": {},
    }
    try:
        if scripted:
            policies = [(p.name, p, False) for p in scripted_policies()]
            if scripted != "all":
                wanted = scripted.split(",")
                policies = [entry for entry in policies if entry[0] in wanted]
        else:
            agent = load_agent(resolved, env.observation_space, env.action_space)
            modes = list(ACTION_MODES) if actions == "both" else [actions]
            policies = [(mode, agent, ACTION_MODES[mode]) for mode in modes]
        for label, policy, explore in policies:
            attempts = [
                [play(env, policy, index, explore=explore) for _ in range(tries)]
                for index in range(1, len(rooms) + 1)
            ]
            rows = summarize(rooms, attempts)
            results["policies"][label] = {"score": score(rows), "rooms": rows}
            print(format_table(f"{label} on {suite_name}", rows), flush=True)
        if not scripted:
            headline = (
                "sampled" if "sampled" in results["policies"] else next(iter(results["policies"]))
            )
            results["score"] = results["policies"][headline]["score"]
    finally:
        env.close()
    write_results(output, resolved, suite_name, results)
    return 0


def _run_world(
    *,
    suite_name: str,
    checkpoint: Path | None,
    scripted: str | None,
    actions: str,
    episodes: int | None,
    params: HeadlessEnvParams,
    game: Path,
    work: Path,
    output: Path | None,
) -> int:
    suite = world_suite(suite_name)
    env = _open_world(game, work, suite.seconds, params)
    games = episodes or suite.games
    results: dict = {
        "suite": suite_name,
        "suite_hash": world_suite_hash(suite),
        "checkpoint": str(checkpoint) if checkpoint else None,
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "policies": {},
    }
    try:
        if scripted:
            names = [p.name for p in world_baselines()]
            wanted = names if scripted == "all" else scripted.split(",")
            policies = [
                (name, next(p for p in world_baselines() if p.name == name), False)
                for name in wanted
            ]
        else:
            agent = load_agent(checkpoint, env.observation_space, env.action_space)
            modes = list(ACTION_MODES) if actions == "both" else [actions]
            policies = [(mode, agent, ACTION_MODES[mode]) for mode in modes]
        for label, policy, explore in policies:
            played = [
                play_world(env, policy, seed, explore=explore)
                for seed in suite.seeds
                for _ in range(games)
            ]
            summary = summarize_world(played)
            results["policies"][label] = summary
            print(
                format_world(f"{label} on {suite_name} ({suite.seconds} s per game)", summary),
                flush=True,
            )
        if not scripted:
            headline = (
                "sampled" if "sampled" in results["policies"] else next(iter(results["policies"]))
            )
            results["score"] = results["policies"][headline]["score"]
    finally:
        env.close()
    write_results(output, checkpoint, suite_name, results)
    return 0
