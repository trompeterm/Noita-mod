"""Measure headless Noita throughput: N games stepped in parallel with random actions.

    python linux/fps.py --games 4 --seconds 60                 # software OpenGL
    python linux/fps.py --games 4 --seconds 60 --gpu egl       # GPU via VirtualGL

Reports game frames per second for each game and in total (60 = real time). Needs
NOITA_GAME_DIR and NOITA_WORKDIR, like training. The first --warmup seconds after each
game's first reset are not counted.
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import os
import time


def cpu_jiffies() -> tuple[int, int]:
    """(busy, total) CPU jiffies of the whole machine, from /proc/stat."""
    with open("/proc/stat") as f:
        values = [int(v) for v in f.readline().split()[1:]]
    idle = values[3] + values[4]
    return sum(values) - idle, sum(values)


def worker(index: int, args, results, counting_now) -> None:
    import numpy as np

    from noita_rl.envs import make_env

    gpu = args.gpu
    if gpu and args.spread_gpus > 1:  # egl -> egl0, egl1, ... round-robin over the GPUs
        gpu = f"egl{index % args.spread_gpus}"
    env = make_env("noita-headless", {"index": index, "course": "flat,step", "gpu": gpu,
                                      "render_threads": args.render_threads, "fast": args.fast})
    rng = np.random.default_rng(index)
    try:
        env.reset()
        start, frames = time.monotonic(), 0
        counting = False
        while True:
            now = time.monotonic()
            if not counting and now - start >= args.warmup:
                counting, start, frames = True, now, 0
                with counting_now.get_lock():
                    counting_now.value += 1
            if counting and now - start >= args.seconds:
                break
            _, _, terminated, truncated, info = env.step(int(rng.integers(env.action_space.n)))
            frames += env.settings.action_repeat
            if terminated or truncated:
                env.reset()
        results[index] = frames / (time.monotonic() - start)
    finally:
        env.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--games", type=int, default=1)
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--warmup", type=float, default=15)
    parser.add_argument("--gpu", default="", help='VirtualGL device, e.g. "egl" (default: software OpenGL)')
    parser.add_argument("--spread-gpus", type=int, default=1, help="Spread games over this many GPUs (egl0..)")
    parser.add_argument("--render-threads", type=int, default=2, help="llvmpipe threads (software only)")
    parser.add_argument("--fast", action="store_true", help="No drawing, no waiting (env_params.fast)")
    args = parser.parse_args()
    results = mp.Manager().dict()
    counting_now = mp.Value("i", 0)
    processes = [mp.Process(target=worker, args=(i, args, results, counting_now)) for i in range(args.games)]
    for p in processes:
        p.start()
    # CPU use while every game is running (whole machine: meaningful on an exclusive node).
    cores = None
    while counting_now.value < args.games and any(p.is_alive() for p in processes):
        time.sleep(0.5)
    if counting_now.value == args.games:
        busy0, total0 = cpu_jiffies()
        time.sleep(args.seconds * 0.6)
        busy1, total1 = cpu_jiffies()
        cores = (busy1 - busy0) / max(total1 - total0, 1) * os.cpu_count()
    for p in processes:
        p.join()
    rates = [results[i] for i in sorted(results)]
    mode = f"GPU {args.gpu}" + (f" x{args.spread_gpus}" if args.spread_gpus > 1 else "") if args.gpu else "software"
    mode += " fast" if args.fast else ""
    print(f"{mode}: {len(rates)}/{args.games} games, per game " + " ".join(f"{r:.1f}" for r in rates)
          + f" | mean {sum(rates) / max(len(rates), 1):.1f} fps, total {sum(rates):.0f} fps"
          + (f", {cores:.1f} of {os.cpu_count()} cores busy" if cores is not None else ""), flush=True)


if __name__ == "__main__":
    main()
