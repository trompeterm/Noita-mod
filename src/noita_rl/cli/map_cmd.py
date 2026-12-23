import subprocess
import time
from pathlib import Path

import numpy as np

from noita_rl.catalog.load import load_course
from noita_rl.cli.paths import RunKind, new_run, under_output
from noita_rl.cli.replay_cmd import adopt_games
from noita_rl.game.headless import HeadlessGame
from noita_rl.game.headless_instance import NoitaInstance
from noita_rl.game.session import resolve_headless_paths
from noita_rl.game.step import StepCommand

WINDOW = (854, 484)
VIEW = (WINDOW[0] // 2, WINDOW[1] // 2)
TILE = (400, 220)
FRAMES_TO_LOAD = 40
DRAW_WAIT_S = 0.25
MESSAGE_STEPS = 30


def grab(display: int) -> np.ndarray:
    size = f"{WINDOW[0]}x{WINDOW[1]}"
    command = ["ffmpeg", "-loglevel", "error", "-f", "x11grab", "-draw_mouse", "0"]
    command += ["-video_size", size, "-i", f":{display}.0", "-frames:v", "1"]
    command += ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(command, check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(WINDOW[1], WINDOW[0], 3)[::2, ::2]


def write_png(path: Path, image: np.ndarray) -> None:
    height, width, _ = image.shape
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24"]
    command += ["-s", f"{width}x{height}", "-i", "-", str(path)]
    subprocess.run(command, input=image.tobytes(), check=True)


def map_world(
    seed: int,
    *,
    left: int = -900,
    top: int = -500,
    columns: int = 7,
    rows: int = 8,
    game_dir: str | None = None,
    workdir: str | None = None,
    output: Path | None = None,
) -> int:
    game, work = resolve_headless_paths(game_dir, workdir)
    run_dir = under_output(output) if output is not None else new_run(RunKind.MAP, str(seed))
    run_dir.mkdir(parents=True, exist_ok=True)
    adopt_games()
    instance = NoitaInstance(
        game,
        work / "env0",
        load_course(None),
        width=WINDOW[0],
        height=WINDOW[1],
        render_threads=8,
        world="mines",
        fast=True,
        map_view=True,
    )
    camera = instance.game / "noita_rl_camera.txt"
    image = np.zeros((rows * TILE[1], columns * TILE[0], 3), np.uint8)
    env = HeadlessGame(instance)
    try:
        env.reset(world_seed=seed)
        for _ in range(MESSAGE_STEPS):
            env.step(StepCommand(repeat=FRAMES_TO_LOAD))
        env.start_drawing()
        for index in range(columns * rows):
            row, column = divmod(index, columns)
            if row % 2:
                column = columns - 1 - column
            x, y = column * TILE[0], row * TILE[1]
            camera.write_text(f"{left + x + TILE[0] // 2} {top + y + TILE[1] // 2}")
            env.step(StepCommand(repeat=FRAMES_TO_LOAD))
            time.sleep(DRAW_WAIT_S)
            skip_x, skip_y = (VIEW[0] - TILE[0]) // 2, (VIEW[1] - TILE[1]) // 2
            picture = grab(env.capture[0])[skip_y : skip_y + TILE[1], skip_x : skip_x + TILE[0]]
            image[y : y + TILE[1], x : x + TILE[0]] = picture
    finally:
        env.close()
    path = run_dir / f"map_{seed}_{left}_{top}.png"
    write_png(path, image)
    print(f"Wrote {path.resolve()}, {image.shape[1]} x {image.shape[0]} world pixels")
    return 0
