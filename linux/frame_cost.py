"""What does a Noita frame cost, and do the exe patches change the game?

    python linux/frame_cost.py --name fast --patches nowait,noswap [--gpu egl] [--size 1280x720]

One game. A scripted player beats the ten movement rooms (every position and sensor goes into
a hash per room: the same hash means the same game), then the game idles in long steps to
measure its frame rate without the file exchange. Needs NOITA_GAME_DIR and NOITA_WORKDIR.
"""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

from noita_rl.channel import NO_COMMAND
from noita_rl.env import HeadlessNoitaEnv
from noita_rl.platform.linux.instance import NoitaInstance

WAYPOINTS = {1: [(90, 20), (150, 20), (232, 125)], 3: [(30, 120), (30, 25), (130, 30)],
             4: [(14, 30), (14, 120), (130, 130)], 5: [(50, 90), (200, 90), (232, 125)],
             7: [(50, 108), (200, 108), (232, 125)], 9: [(50, 90), (200, 90), (232, 125)]}
for mirror, room in ((2, 1), (6, 5), (8, 7), (10, 9)):
    WAYPOINTS[mirror] = [(256 - x, y) for x, y in WAYPOINTS[room]]


def cpu_seconds(marker: bytes, xvfb: int) -> dict[str, float]:
    """CPU seconds so far of this game's processes, by program."""
    used: dict[str, float] = {}
    for proc in Path("/proc").iterdir():
        try:
            if not proc.name.isdigit() or (marker not in (proc / "environ").read_bytes() and int(proc.name) != xvfb):
                continue
            name, rest = (proc / "stat").read_text().split("(", 1)[1].rsplit(")", 1)
            fields = rest.split()
            used[name] = used.get(name, 0) + (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
        except OSError:
            continue
    return used


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", required=True)
    parser.add_argument("--patches", default="")
    parser.add_argument("--gpu", default="")
    parser.add_argument("--size", default="1280x720")
    args = parser.parse_args()
    rooms = json.loads(Path("courses/movement.json").read_text(encoding="utf-8"))["rooms"]
    width, height = map(int, args.size.split("x"))
    workdir = Path(os.environ["NOITA_WORKDIR"]) / args.name
    instance = NoitaInstance(Path(os.environ["NOITA_GAME_DIR"]), workdir, rooms, gpu=args.gpu, width=width,
                             height=height, patches=[p for p in args.patches.split(",") if p])
    env = HeadlessNoitaEnv(game_dir="", workdir="", rooms=rooms, instance=instance)
    result = {"name": args.name, "rooms": {}}
    try:
        started = time.monotonic()
        env.reset(options={"room": 1})
        result["startup_s"] = round(time.monotonic() - started, 1)
        started, first = time.monotonic(), env._packet.frame
        for number in range(1, 11):
            obs, _ = env.reset(options={"room": number})
            trace, goals, done = hashlib.sha256(obs.tobytes()), list(WAYPOINTS[number]), False
            start = hashlib.sha256(obs.tobytes()).hexdigest()[:6]
            while not done:
                p = env._packet
                dx, ty = goals[0][0] - p.x, goals[0][1]
                if len(goals) > 1 and abs(dx) < 8 and abs(p.y - ty) < 14:
                    goals.pop(0)
                    continue
                side = 0 if abs(dx) < 4 else (1 if dx < 0 else 2)
                up = p.y > ty or (p.vy > 60 and p.y > ty - 25)
                obs, _, terminated, truncated, info = env.step(side + (3 if up else 0))
                trace.update(obs.tobytes())
                done = terminated or truncated
            result["rooms"][number] = [info["reason"], info["steps"], round(info["episode_return"], 3),
                                       start, trace.hexdigest()[:6]]
        result["fps_4_frame_steps"] = round((env._packet.frame - first) / (time.monotonic() - started), 1)
        env.reset(options={"room": 1})
        marker = f"WINEPREFIX={instance.prefix}".encode()
        before, first, started = cpu_seconds(marker, instance._xvfb.pid), env._packet.frame, time.monotonic()
        while env._packet.frame - first < 1500:  # a room lasts 1800 frames
            env._packet = env.channel.act(0, NO_COMMAND, 250, 60)
        frames, seconds = env._packet.frame - first, time.monotonic() - started
        after = cpu_seconds(marker, instance._xvfb.pid)
        result["fps_free"] = round(frames / seconds, 1)
        result["cpu_ms_per_frame"] = {k: round((v - before.get(k, 0)) * 1000 / frames, 2) for k, v in after.items()
                                      if v - before.get(k, 0) > 0.05}
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        env.close()
        print("RESULT " + json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
