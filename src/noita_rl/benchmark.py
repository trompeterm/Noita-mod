"""`noita-rl benchmark`: score an agent on a frozen set of test rooms (headless Noita).

    noita-rl benchmark runs/<run>                     # its latest checkpoint, suite movement_v1
    noita-rl benchmark runs/<run>/checkpoints/step_000050000 --episodes 3
    noita-rl benchmark --scripted                     # check every room is solvable
    noita-rl benchmark runs/<run> --suite world_v1    # the real game (noita_rl.world)

Training rooms change as the curriculum changes; these never do. A suite is versioned
(`movement_v1`) and pinned by a hash in the tests: changing a room means a new suite
version, never an edit, so scores from different weeks stay comparable.

Noita isn't deterministic: the same actions in the same room can take 3.7 s one time and
8 s the next, so each room gets several attempts (--episodes, default 3).

Each room has a track (the skill it tests) and a difficulty. In v1 the difficulties are
hand-assigned tiers (0 easiest .. 1 hardest), an ordering rather than a calibrated scale.
Rooms marked `trained` are the rooms the early runs trained on (flat, step): they are
reported as controls and left out of the score, which is the mean success rate over the
held-out rooms.

An agent is scored twice: with actions sampled from its policy, as in training (`sampled`,
the headline score), and with its most likely action every step (`greedy`). Many policies
only succeed sampled: a greedy PPO agent that rarely prefers "jump" never jumps. The gap
between the two shows how much the agent relies on randomness.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from noita_rl.provision import STEEL, Room, flat_room, step_room
from noita_rl.train import positive_int

ROCK, LAVA = 2, 6  # EditorModel.materials (1-based): air, rock, wood, steel, water, lava, snow, gold
MAX_COURSE = 12  # EditorModel.max_course: the mod ignores rooms beyond this
ACTION_MODES = {"sampled": True, "greedy": False}  # mode -> explore
INFRA_REASONS = ("crash", "desync")  # the game failed, not the agent: retried, not scored


@dataclass(frozen=True)
class BenchRoom:
    room: Room
    track: str
    difficulty: float
    trained: bool = False  # a control room the early runs trained on; not in the score


def fill(room: Room, x0: int, y0: int, x1: int, y1: int, material: int) -> Room:
    """Set every cell in the inclusive rectangle (x0, y0)..(x1, y1)."""
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            room.set(x, y, material)
    return room


def facing_left(name: str) -> Room:
    """Spawn on the right, goal on the left: the mirror of the default room."""
    return Room(name, spawn=(28, 16), goal=(1, 14, 4, 17))


def movement_v1() -> list[BenchRoom]:
    """Reach the goal: walking, jumping, levitating, a hazard. 30 s per attempt.

    The room is 32 x 20 cells of 8 px; rows 18-19 are the steel floor, so the player
    stands on row 17. Every room was solved in the real game by a scripted policy
    (`noita-rl benchmark --scripted`). Frozen: never edit these rooms; add movement_v2.
    """
    tunnel = fill(Room("mv_tunnel"), 10, 1, 21, 14, ROCK)  # 3-cell-high passage
    wall3 = fill(Room("mv_wall3"), 15, 15, 16, 17, STEEL)
    wall3_left = fill(facing_left("mv_wall3_left"), 15, 15, 16, 17, STEEL)
    lava_gap = fill(Room("mv_lava_gap", spawn=(3, 14), goal=(27, 11, 30, 14)), 1, 15, 30, 17, ROCK)
    fill(lava_gap, 13, 15, 17, 17, LAVA)  # a 5-cell lava pit in a raised floor
    ledge = fill(Room("mv_ledge", goal=(26, 9, 30, 11)), 23, 12, 30, 17, ROCK)  # goal on a 6-cell ledge
    wall7 = fill(Room("mv_wall7"), 15, 11, 16, 17, STEEL)  # too high to jump: levitate
    return [
        BenchRoom(flat_room(), "movement", 0.0, trained=True),
        BenchRoom(step_room(), "movement", 0.2, trained=True),
        BenchRoom(facing_left("mv_left"), "movement", 0.1),
        BenchRoom(tunnel, "movement", 0.2),
        BenchRoom(wall3, "movement", 0.3),
        BenchRoom(wall3_left, "movement", 0.35),
        BenchRoom(lava_gap, "movement", 0.5),
        BenchRoom(ledge, "movement", 0.55),
        BenchRoom(wall7, "movement", 0.7),
    ]


SUITES: dict[str, Callable[[], list[BenchRoom]]] = {"movement_v1": movement_v1}


def suite(name: str) -> list[BenchRoom]:
    try:
        rooms = SUITES[name]()
    except KeyError:
        raise ValueError(f"Unknown suite {name!r}. Available: {', '.join(sorted(SUITES))}") from None
    if len(rooms) > MAX_COURSE:
        raise ValueError(f"Suite {name} has {len(rooms)} rooms; a course holds at most {MAX_COURSE}")
    return rooms


def suite_hash(rooms: list[BenchRoom]) -> str:
    """Fingerprint of a suite's rooms and labels (pinned in tests/test_benchmark.py)."""
    text = "\n".join(f"{r.room.encode()}|{r.track}|{r.difficulty}|{r.trained}" for r in rooms)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


class ScriptedPolicy:
    """Repeats a fixed rhythm of actions, e.g. 6 steps of right+jump then 4 of right.

    Used to show a room is solvable, not to play well. Holding jump (with or without a
    direction) levitates until the fuel runs out, and holding it doesn't re-jump on landing,
    so hopping and climbing need a rhythm.
    """

    def __init__(self, name: str, pattern: list[tuple[tuple[str, ...], int]]) -> None:
        from noita_rl.env import MOVEMENT_ACTIONS

        self.name = name
        self.sequence = [MOVEMENT_ACTIONS.index(buttons) for buttons, count in pattern for _ in range(count)]
        self.reset()

    def reset(self) -> None:
        self.t = 0

    def act(self, obs, explore: bool = False) -> int:
        action = self.sequence[self.t % len(self.sequence)]
        self.t += 1
        return action


def scripted_policies() -> list[ScriptedPolicy]:
    policies = []
    for side in ("left", "right"):
        jump = (side, "jump")
        policies += [
            ScriptedPolicy(f"walk_{side}", [((side,), 1)]),
            ScriptedPolicy(f"hop_{side}", [(jump, 6), ((side,), 4)]),  # short jumps
            # Levitation: rise straight up, then drift sideways.
            ScriptedPolicy(f"climb_{side}", [(("jump",), 10), ((side,), 4)]),
            ScriptedPolicy(f"climb_high_{side}", [(("jump",), 20), ((side,), 10)]),
            ScriptedPolicy(f"glide_{side}", [(jump, 24), ((side,), 4)]),  # long diagonal flights
        ]
    return policies


def play(env, policy, room: int, explore: bool, max_tries: int = 3, recorder=None,
         label: str = "", record_id: int | None = None) -> dict:
    """One scored attempt at a room; a crashed or desynced attempt is replayed."""
    from noita_rl.video import capture_frame

    infra = 0
    for _ in range(max_tries):
        if hasattr(policy, "reset"):
            policy.reset()
        obs, info = env.reset(options={"room": room})
        episode_return = 0.0
        if recorder is not None:
            name_info = {**info, "room_name": info.get("room_name") or f"room{room}", "room": room,
                         "reason": label or info.get("reason", "attempt")}
            recorder.start_episode(record_id if record_id is not None else room, name_info)
            recorder.add_frame(capture_frame(env))
        while True:
            obs, reward, terminated, truncated, info = env.step(policy.act(obs, explore=explore))
            episode_return += reward
            if recorder is not None:
                recorder.add_frame(capture_frame(env))
            if terminated or truncated:
                break
        if recorder is not None:
            recorder.close_episode()
        if info["reason"] not in INFRA_REASONS:
            return {"reason": info["reason"], "success": bool(info["is_success"]),
                    "seconds": info["steps"] / 60, "return": episode_return, "infra_failures": infra}
        infra += 1
    return {"reason": "infra", "success": False, "seconds": 0.0, "return": 0.0, "infra_failures": infra}


def summarize(rooms: list[BenchRoom], attempts: list[list[dict]]) -> list[dict]:
    rows = []
    for bench, tries in zip(rooms, attempts):
        scored = [t for t in tries if t["reason"] != "infra"]
        wins = [t for t in scored if t["success"]]
        rows.append({
            "room": bench.room.name, "track": bench.track, "difficulty": bench.difficulty,
            "trained": bench.trained, "attempts": len(scored),
            "success_rate": len(wins) / len(scored) if scored else None,
            "mean_seconds_to_goal": sum(t["seconds"] for t in wins) / len(wins) if wins else None,
            "reasons": [t["reason"] for t in tries],
            "infra_failures": sum(t["infra_failures"] for t in tries),
        })
    return rows


def score(rows: list[dict]) -> float | None:
    """Mean success rate over the held-out (not trained) rooms; each room counts equally."""
    rates = [r["success_rate"] for r in rows if not r["trained"] and r["success_rate"] is not None]
    return sum(rates) / len(rates) if rates else None


def format_table(label: str, rows: list[dict]) -> str:
    lines = [label, f"  {'room':<16}{'diff':>5}  {'success':>8}  {'time':>6}  reasons"]
    for r in sorted(rows, key=lambda r: (not r["trained"], r["difficulty"])):
        rate = "-" if r["success_rate"] is None else f"{r['success_rate']:.0%}"
        time = "-" if r["mean_seconds_to_goal"] is None else f"{r['mean_seconds_to_goal']:.1f}s"
        name = r["room"] + (" *" if r["trained"] else "")
        lines.append(f"  {name:<16}{r['difficulty']:>5.2f}  {rate:>8}  {time:>6}  {','.join(r['reasons'])}")
    value = score(rows)
    lines.append(f"  score (held-out rooms): {'-' if value is None else f'{value:.0%}'}"
                 "   (* = trained on, not scored)")
    return "\n".join(lines)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("checkpoint", type=Path, nargs="?",
                        help="Run directory or checkpoint to score (omit with --scripted)")
    from noita_rl.world import WORLD_SUITES

    parser.add_argument("--suite", default="movement_v1",
                        help=f"Test rooms: {', '.join(sorted(SUITES))}; the real game: {', '.join(sorted(WORLD_SUITES))}")
    parser.add_argument("--episodes", type=positive_int,
                        help="Attempts per room (default: 3; Noita isn't deterministic, so one can mislead), "
                             "or games per seed in a world suite (default: the suite's, 2 for world_v1)")
    parser.add_argument("--jobs", type=positive_int, default=1,
                        help="World suites: games played at once, one process each (default: 1)")
    parser.add_argument("--scripted", nargs="?", const="all", metavar="NAMES",
                        help="Score simple hold-one-action policies instead (shows each room is solvable; in a "
                             "world suite, the baselines: noop, random, hop_right, hop_left); "
                             "optionally only these, comma-separated (e.g. hop_right)")
    parser.add_argument("--actions", choices=["both", *ACTION_MODES], default="both",
                        help="Agent action choice: sampled as in training (the headline score), greedy "
                             "(most likely action), or both (default)")
    parser.add_argument("--action-repeat", type=positive_int, help="Game frames per action (default: the run's, or 4)")
    parser.add_argument("--game-dir", default="", help="Noita install (default: $NOITA_GAME_DIR)")
    parser.add_argument("--workdir", default="", help="Scratch directory (default: $NOITA_WORKDIR)")
    parser.add_argument("--output", type=Path, help="Result JSON (default: <run>/benchmarks/<suite>-<time>.json)")
    parser.add_argument("--record", action=argparse.BooleanOptionalAction, default=None,
                        help="Save MP4 clips for each scored attempt (default: on for headless)")
    parser.add_argument("--output-dir", type=Path, help="Directory for videos (default: outputs/benchmark/...)")
    parser.add_argument("--no-mlflow", action="store_true", help="Do not log this benchmark to MLflow")
    parser.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    from noita_rl.envs import make_env
    from noita_rl.evaluate import run_config
    from noita_rl.world import WORLD_SUITES

    if (args.checkpoint is None) == (not args.scripted):
        raise SystemExit("Give a checkpoint to score, or --scripted (not both)")
    checkpoint = config = None
    if args.checkpoint is not None:
        from noita_rl.agents.registry import resolve_checkpoint

        checkpoint = resolve_checkpoint(args.checkpoint)
        config = run_config(checkpoint)
    action_repeat = args.action_repeat or (config or {}).get("env_params", {}).get("action_repeat", 4)
    if args.suite in WORLD_SUITES:
        return run_world_suite(args, checkpoint, action_repeat)
    args.episodes = args.episodes or 3
    rooms = suite(args.suite)
    headless_params = {"game_dir": args.game_dir, "workdir": args.workdir,
                       "course": [r.room.encode() for r in rooms], "action_repeat": action_repeat,
                       "overlay": args.record is not False}
    env = make_env("noita-headless", headless_params)
    from noita_rl.video import EpisodeRecorder, can_record, default_output_dir

    do_record = args.record if args.record is not None else can_record(env)
    video_dir = None
    if do_record:
        label = args.suite + (f"_{checkpoint.name}" if checkpoint else "_scripted")
        video_dir = args.output_dir or default_output_dir("benchmark", label)
        try:
            EpisodeRecorder(video_dir / "videos")
            print(f"Recording benchmark attempts to {video_dir / 'videos'}", flush=True)
        except ImportError:
            print("Install imageio for recording: uv sync --extra training", flush=True)
            do_record = False
    tracker = None
    if not args.no_mlflow:
        from noita_rl.tracking import start_benchmark_run

        tracker = start_benchmark_run(checkpoint, args.suite, config)
    results: dict = {"suite": args.suite, "suite_hash": suite_hash(rooms), "episodes_per_room": args.episodes,
                     "action_repeat": action_repeat,
                     "checkpoint": str(checkpoint) if checkpoint else None,
                     "time": datetime.now().isoformat(timespec="seconds"), "policies": {}}
    try:
        if args.scripted:  # scripted policies ignore the action mode: play them once
            policies = [(p.name, p, False) for p in scripted_policies()]
            if args.scripted != "all":
                wanted = args.scripted.split(",")
                policies = [entry for entry in policies if entry[0] in wanted]
                if len(policies) != len(wanted):
                    raise SystemExit(f"Unknown scripted policy in {args.scripted!r}: use "
                                     + ", ".join(p.name for p in scripted_policies()))
        else:
            from noita_rl.agents import load_agent

            agent = load_agent(checkpoint, env.observation_space, env.action_space)
            modes = list(ACTION_MODES) if args.actions == "both" else [args.actions]
            policies = [(mode, agent, ACTION_MODES[mode]) for mode in modes]
            results["agent"], results["steps_done"] = agent.name, agent.steps_done
        for label, policy, explore in policies:
            attempts = [[play(env, policy, index, explore,
                               recorder=EpisodeRecorder(video_dir / "videos" / label) if do_record else None,
                               label=f"{rooms[index - 1].room.name}_{attempt}",
                               record_id=index * 1000 + attempt)
                         for attempt in range(1, args.episodes + 1)]
                        for index in range(1, len(rooms) + 1)]
            rows = summarize(rooms, attempts)
            results["policies"][label] = {"score": score(rows), "rooms": rows}
            print(format_table(f"{label} on {args.suite}", rows), flush=True)
        if not args.scripted:
            headline = "sampled" if "sampled" in results["policies"] else modes[0]
            results["score"], results["score_actions"] = results["policies"][headline]["score"], headline
            scores = {mode: r["score"] for mode, r in results["policies"].items()}
            print("Score: " + ", ".join(f"{mode} {'-' if v is None else f'{v:.0%}'}" for mode, v in scores.items()),
                  flush=True)
    finally:
        env.close()
        if tracker:
            tracker.finish_benchmark(results, video_dir=video_dir)
    if args.scripted:
        best = {}
        for label, result in results["policies"].items():
            for row in result["rooms"]:
                if row["success_rate"]:
                    best.setdefault(row["room"], label)
        unsolved = [r.room.name for r in rooms if r.room.name not in best]
        print("Solvable by a scripted policy: " + ", ".join(f"{k} ({v})" for k, v in best.items()), flush=True)
        if unsolved:
            print("No scripted policy solved: " + ", ".join(unsolved)
                  + " (may still be solvable; check by playing it)", flush=True)
    write_results(args, checkpoint, results)
    return 0


def write_results(args: argparse.Namespace, checkpoint: Path | None, results: dict) -> None:
    output = args.output
    if output is None and checkpoint is not None:
        run_dir = next((p for p in (checkpoint, checkpoint.parent, checkpoint.parent.parent)
                        if (p / "config.json").is_file()), checkpoint.parent)
        output = run_dir / "benchmarks" / f"{args.suite}-{datetime.now():%Y%m%d-%H%M%S}.json"
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {output}", flush=True)


def run_world_suite(args: argparse.Namespace, checkpoint: Path | None, action_repeat: int) -> int:
    """The real game (noita_rl.world): every policy plays every seed of the suite."""
    from noita_rl.world import run_world, world_baselines, world_suite

    args.episodes = args.episodes or world_suite(args.suite).games
    results = {"suite": args.suite, "action_repeat": action_repeat,
               "checkpoint": str(checkpoint) if checkpoint else None,
               "time": datetime.now().isoformat(timespec="seconds"), "policies": {}}
    if args.scripted:
        names = [p.name for p in world_baselines()]
        wanted = names if args.scripted == "all" else args.scripted.split(",")
        unknown = [n for n in wanted if n not in names]
        if unknown:
            raise SystemExit(f"Unknown baseline {', '.join(unknown)}: use {', '.join(names)}")
        policies = [(name, name, False) for name in wanted]
    else:
        modes = list(ACTION_MODES) if args.actions == "both" else [args.actions]
        policies = [(mode, "agent", ACTION_MODES[mode]) for mode in modes]
    run_world(args, results, policies, checkpoint, action_repeat)
    if not args.scripted:
        headline = "sampled" if "sampled" in results["policies"] else modes[0]
        results["score"], results["score_actions"] = results["policies"][headline]["score"], headline
        scores = {mode: r["score"] for mode, r in results["policies"].items()}
        print("Score (mean underground depth): " + ", ".join(f"{mode} {'-' if v is None else f'{v:.0f} px'}"
                                                 for mode, v in scores.items()), flush=True)
    write_results(args, checkpoint, results)
    return 0
