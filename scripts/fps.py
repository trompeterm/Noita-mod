from __future__ import annotations

import argparse
import multiprocessing as mp
import os
import time


def cpu_jiffies() -> tuple[int, int]:
    with open("/proc/stat") as f:
        values = [int(v) for v in f.readline().split()[1:]]
    idle = values[3] + values[4]
    return sum(values) - idle, sum(values)


def worker(index: int, args, results, counting_now) -> None:
    import numpy as np

    from noita_rl.env_params import HeadlessEnvParams
    from noita_rl.game.session import open_headless, resolve_headless_paths

    gpu = args.gpu
    if gpu and args.spread_gpus > 1:
        gpu = f"egl{index % args.spread_gpus}"
    game_dir, workdir = resolve_headless_paths(
        os.environ.get("NOITA_GAME_DIR"),
        os.environ.get("NOITA_WORKDIR"),
    )
    params = HeadlessEnvParams(
        course="flat,step",
        room=1,
        action_repeat=4,
        render_threads=args.render_threads,
        gpu=gpu or "auto",
    )
    env = open_headless(game_dir, workdir, params, index=index)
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
            frames += env.action_repeat
            if terminated or truncated:
                env.reset()
        results[index] = frames / (time.monotonic() - start)
    finally:
        env.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Measure headless Noita throughput: N games stepped in parallel with random actions."
    )
    parser.add_argument("--games", type=int, default=1)
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--warmup", type=float, default=15)
    default_gpu = os.environ.get("NOITA_GPU", "")
    if not default_gpu and os.environ.get("CUDA_VISIBLE_DEVICES", "").strip():
        default_gpu = "auto"
    parser.add_argument(
        "--gpu",
        default=default_gpu,
        help='VirtualGL device ("auto" on Slurm GPU nodes; default: software OpenGL)',
    )
    parser.add_argument(
        "--spread-gpus", type=int, default=1, help="Spread games over this many GPUs (egl0..)"
    )
    parser.add_argument(
        "--render-threads", type=int, default=2, help="llvmpipe threads (software only)"
    )
    args = parser.parse_args()
    results = mp.Manager().dict()
    counting_now = mp.Value("i", 0)
    processes = [
        mp.Process(target=worker, args=(i, args, results, counting_now)) for i in range(args.games)
    ]
    for p in processes:
        p.start()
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
    mode = (
        f"GPU {args.gpu}" + (f" x{args.spread_gpus}" if args.spread_gpus > 1 else "")
        if args.gpu
        else "software"
    )
    print(
        f"{mode}: {len(rates)}/{args.games} games, per game "
        + " ".join(f"{r:.1f}" for r in rates)
        + f" | mean {sum(rates) / max(len(rates), 1):.1f} fps, total {sum(rates):.0f} fps"
        + (f", {cores:.1f} of {os.cpu_count()} cores busy" if cores is not None else ""),
        flush=True,
    )


if __name__ == "__main__":
    main()
