import csv
import ctypes
import json
import random
import time
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import numpy as np

from noita_rl.cli.paths import RunKind, new_run, under_output
from noita_rl.env import draw_world_seed
from noita_rl.env_params import HeadlessEnvParams
from noita_rl.game.session import open_headless, resolve_headless_paths
from noita_rl.game.x11_video import X11Recorder

if TYPE_CHECKING:
    from noita_rl.env import CourseEnv

HEADS = ("move", "vert", "aim_bin", "aim_r", "fire", "alt", "wand", "shop")
FRAMES_PER_S = 60
WARM_UP_MOVES = 30
PR_SET_CHILD_SUBREAPER = 36


class Move(NamedTuple):
    step: int
    action: tuple[int, ...]
    x: float
    y: float


class Attempt(NamedTuple):
    env_id: int
    number: int
    moves: list[Move]


def find_attempt(trace: Path, step: int) -> Attempt:
    moves: dict[int, list[Move]] = {}
    numbers: dict[int, int] = {}
    last: dict[int, tuple[int, bool]] = {}
    found: int | None = None
    with trace.open(encoding="utf-8", newline="") as file:
        rows = csv.DictReader(line.replace("\0", "") for line in file)
        if missing := {*HEADS} - {*(rows.fieldnames or [])}:
            msg = f"{trace} doesn't log {sorted(missing)}, so its moves can't be played again"
            raise ValueError(msg)
        for row in rows:
            if None in row.values():
                break
            env_id, steps = int(row["env"]), int(row["steps"])
            before, ended = last.get(env_id, (0, True))
            if ended or steps < before:
                if env_id == found:
                    break
                numbers[env_id] = numbers.get(env_id, 0) + 1
                moves[env_id] = []
            last[env_id] = (steps, row["terminal"] == "True")
            action = tuple(int(row[head]) for head in HEADS)
            move = Move(int(row["step"]), action, float(row["x"]), float(row["y"]))
            moves[env_id].append(move)
            if move.step == step:
                found = env_id
    if found is None:
        msg = f"{trace} has no step {step}"
        raise ValueError(msg)
    return Attempt(found, numbers[found], moves[found])


def attempt_world(game: int, number: int) -> int:
    rng = random.Random(game)  # noqa: S311
    return [draw_world_seed(rng) for _ in range(number)][-1]


def adopt_games() -> None:
    ctypes.CDLL("libc.so.6").prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0)


def play_moves(
    env: "CourseEnv", moves: list[Move], first: int, last: int, video: Path
) -> int | None:
    recorder: X11Recorder | None = None
    due = 0.0
    try:
        for index, move in enumerate(moves[: last + 1]):
            if index == max(0, first - WARM_UP_MOVES):
                env.game.start_drawing()
            if index == first:
                recorder = X11Recorder(*env.game.capture, video)
                recorder.start()
                due = time.monotonic()
            *_, info = env.step(np.asarray(move.action, dtype=np.int64))
            if (round(info["x"], 2), round(info["y"], 2)) != (move.x, move.y):
                return index
            if recorder is not None:
                now = time.monotonic()
                due = max(due + env.action_repeat / FRAMES_PER_S, now)
                time.sleep(due - now)
    finally:
        if recorder is not None:
            recorder.stop()
    return None


def replay(
    run: Path,
    step: int,
    *,
    before: int = 450,
    after: int = 150,
    game_dir: str | None = None,
    workdir: str | None = None,
    output: Path | None = None,
) -> int:
    config = json.loads((run / "config.json").read_text(encoding="utf-8"))
    params = HeadlessEnvParams.from_mapping(config["headless"])
    if params.world != "mines" or not params.fast:
        print("Only fast Mines runs can be played again")
        return 1
    params.render_threads = 8
    attempt = find_attempt(run / "trace.csv", step)
    target = next(i for i, move in enumerate(attempt.moves) if move.step == step)
    first, last = max(0, target - before), min(len(attempt.moves) - 1, target + after)
    game = config["seed"] * config["num_envs"] + attempt.env_id
    seed = attempt_world(game, attempt.number)
    run_dir = under_output(output) if output is not None else new_run(RunKind.REPLAY, str(step))
    run_dir.mkdir(parents=True, exist_ok=True)
    video = run_dir / "replay.mp4"
    print(
        f"game {attempt.env_id}, attempt {attempt.number}, world {seed}: "
        f"playing {last + 1} moves, filming from move {first}",
        flush=True,
    )
    adopt_games()
    env = open_headless(*resolve_headless_paths(game_dir, workdir), params, index=game)
    try:
        env.reset(options={"world_seed": seed})
        wrong = play_moves(env, attempt.moves, first, last, video)
    finally:
        env.close()
    if wrong is not None:
        print(f"Not the same game: move {wrong} ended in another place than in the log")
        return 1
    print(f"All {last + 1} moves ended where the log says")
    print(f"Wrote video to {video.resolve()}")
    return 0
