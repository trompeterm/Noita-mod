import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from noita_rl.catalog.nre3 import encode, problem
from noita_rl.combat import combat_from_buttons
from noita_rl.generator import movement_v1_rooms

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    import gymnasium as gym
    import numpy as np

    from noita_rl.agents.base import Agent
    from noita_rl.catalog.nre3 import Room

MAX_COURSE = 12
ACTION_MODES = {"sampled": True, "greedy": False}
INFRA_REASONS = ("crash", "desync")
_MOVEMENT_V1_META = (
    ("movement", 0.0, True),
    ("movement", 0.2, True),
    ("movement", 0.1, False),
    ("movement", 0.2, False),
    ("movement", 0.3, False),
    ("movement", 0.35, False),
    ("movement", 0.5, False),
    ("movement", 0.55, False),
    ("movement", 0.7, False),
)


@dataclass(frozen=True)
class BenchRoom:
    room: "Room"
    track: str
    difficulty: float
    trained: bool = False


def movement_v1() -> list[BenchRoom]:
    rooms = movement_v1_rooms()
    return [
        BenchRoom(room, track, difficulty, trained=trained)
        for room, (track, difficulty, trained) in zip(rooms, _MOVEMENT_V1_META, strict=True)
    ]


SUITES: dict[str, "Callable[[], list[BenchRoom]]"] = {"movement_v1": movement_v1}


def suite(name: str) -> list[BenchRoom]:
    try:
        rooms = SUITES[name]()
    except KeyError:
        msg = f"Unknown suite {name!r}. Available: {', '.join(sorted(SUITES))}"
        raise ValueError(msg) from None
    if len(rooms) > MAX_COURSE:
        msg = f"Suite {name} has {len(rooms)} rooms; a course holds at most {MAX_COURSE}"
        raise ValueError(msg)
    return rooms


def suite_hash(rooms: list[BenchRoom]) -> str:
    text = "\n".join(f"{encode(r.room)}|{r.track}|{r.difficulty}|{r.trained}" for r in rooms)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


class ScriptedPolicy:
    def __init__(self, name: str, pattern: list[tuple[tuple[str, ...], int]]) -> None:
        self.name = name
        self.sequence = [
            combat_from_buttons(buttons) for buttons, count in pattern for _ in range(count)
        ]
        self.reset()

    def reset(self) -> None:
        self.t = 0

    def act(self, obs: "np.ndarray", *, explore: bool = True) -> "np.ndarray":
        del obs, explore
        action = self.sequence[self.t % len(self.sequence)]
        self.t += 1
        return action


def scripted_policies() -> list[ScriptedPolicy]:
    policies = []
    for side in ("left", "right"):
        jump = (side, "jump")
        policies += [
            ScriptedPolicy(f"walk_{side}", [((side,), 1)]),
            ScriptedPolicy(f"hop_{side}", [(jump, 6), ((side,), 4)]),
            ScriptedPolicy(f"climb_{side}", [(("jump",), 10), ((side,), 4)]),
            ScriptedPolicy(f"climb_high_{side}", [(("jump",), 20), ((side,), 10)]),
            ScriptedPolicy(f"glide_{side}", [(jump, 24), ((side,), 4)]),
        ]
    return policies


def play(
    env: "gym.Env",
    policy: "ScriptedPolicy | Agent",
    room: int,
    *,
    explore: bool,
    max_tries: int = 3,
) -> dict:
    infra = 0
    for _ in range(max_tries):
        if hasattr(policy, "reset"):
            policy.reset()
        if hasattr(policy, "reset_episode"):
            policy.reset_episode()
        obs, info = env.reset(options={"room": room})
        episode_return = 0.0
        while True:
            obs, reward, terminated, truncated, info = env.step(policy.act(obs, explore=explore))
            episode_return += reward
            if terminated or truncated:
                break
        if info["reason"] not in INFRA_REASONS:
            return {
                "reason": info["reason"],
                "success": bool(info["is_success"]),
                "seconds": info["steps"] / 60,
                "return": episode_return,
                "infra_failures": infra,
            }
        infra += 1
    return {
        "reason": "infra",
        "success": False,
        "seconds": 0.0,
        "return": 0.0,
        "infra_failures": infra,
    }


def summarize(rooms: list[BenchRoom], attempts: list[list[dict]]) -> list[dict]:
    rows = []
    for bench, tries in zip(rooms, attempts, strict=True):
        scored = [t for t in tries if t["reason"] != "infra"]
        wins = [t for t in scored if t["success"]]
        rows.append(
            {
                "room": bench.room.name,
                "track": bench.track,
                "difficulty": bench.difficulty,
                "trained": bench.trained,
                "attempts": len(scored),
                "success_rate": len(wins) / len(scored) if scored else None,
                "mean_seconds_to_goal": sum(t["seconds"] for t in wins) / len(wins)
                if wins
                else None,
                "reasons": [t["reason"] for t in tries],
                "infra_failures": sum(t["infra_failures"] for t in tries),
            }
        )
    return rows


def score(rows: list[dict]) -> float | None:
    rates = [r["success_rate"] for r in rows if not r["trained"] and r["success_rate"] is not None]
    return sum(rates) / len(rates) if rates else None


def format_table(label: str, rows: list[dict]) -> str:
    lines = [label, f"  {'room':<16}{'diff':>5}  {'success':>8}  {'time':>6}  reasons"]
    for r in sorted(rows, key=lambda r: (not r["trained"], r["difficulty"])):
        rate = "-" if r["success_rate"] is None else f"{r['success_rate']:.0%}"
        time = "-" if r["mean_seconds_to_goal"] is None else f"{r['mean_seconds_to_goal']:.1f}s"
        name = r["room"] + (" *" if r["trained"] else "")
        lines.append(
            f"  {name:<16}{r['difficulty']:>5.2f}  {rate:>8}  {time:>6}  {','.join(r['reasons'])}"
        )
    value = score(rows)
    lines.append(
        f"  score (held-out rooms): {'-' if value is None else f'{value:.0%}'}"
        "   (* = trained on, not scored)"
    )
    return "\n".join(lines)


def write_results(
    output: "Path | None", checkpoint: "Path | None", suite_name: str, results: dict
) -> None:
    if output is None and checkpoint is not None:
        run_dir = next(
            (
                p
                for p in (checkpoint, checkpoint.parent, checkpoint.parent.parent)
                if (p / "config.json").is_file()
            ),
            checkpoint.parent,
        )
        output = run_dir / "benchmarks" / f"{suite_name}-{datetime.now(UTC):%Y%m%d-%H%M%S}.json"
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {output}", flush=True)


def suite_blueprints(name: str) -> list[str]:
    rooms = suite(name)
    for bench in rooms:
        issue = problem(bench.room)
        if issue:
            msg = f"{bench.room.name}: {issue}"
            raise ValueError(msg)
    return [encode(bench.room) for bench in rooms]
