import argparse
import csv
import heapq
import json
import math
import shutil
from collections import Counter, deque
from contextlib import nullcontext
from pathlib import Path
from random import Random
from typing import TYPE_CHECKING

import numpy as np

from noita_rl.agents import load_agent
from noita_rl.env_params import HeadlessEnvParams
from noita_rl.game.session import open_headless, resolve_headless_paths
from noita_rl.game.x11_video import X11Recorder

if TYPE_CHECKING:
    from noita_rl.spaces import AgentPacket


SIZE = 12
RADIUS = 8


class Navigator:
    def __init__(self, survey: Path, rng: Random) -> None:
        self.survey = survey
        self.rng = rng
        self.graph: dict[tuple[int, int], set[tuple[int, int]]] = {}
        self.visits: Counter[tuple[int, int]] = Counter()
        self.portals: list[tuple[float, float, str]] = []
        self.survey_frame = -1
        self.waypoint: tuple[int, int] | None = None
        self.target: tuple[int, int] | None = None
        self.history: deque[tuple[float, float]] = deque(maxlen=21)
        self.recover_until = 0
        self.recovery = (0, 0)

    def read(self) -> None:
        if not self.survey.is_file():
            return
        lines = self.survey.read_text(encoding="utf-8").splitlines()
        if len(lines) < 2 * RADIUS + 2:
            return
        frame, gx, gy = map(int, lines[0].split())
        if frame == self.survey_frame:
            return
        self.survey_frame = frame
        for dy, row in enumerate(lines[1 : 2 * RADIUS + 2], -RADIUS):
            for dx, mask in enumerate(row, -RADIUS):
                node = gx + dx, gy + dy
                for bit, neighbor in ((1, (node[0] + 1, node[1])), (2, (node[0], node[1] + 1))):
                    if int(mask) & bit:
                        self.graph.setdefault(node, set()).add(neighbor)
                        self.graph.setdefault(neighbor, set()).add(node)
                    elif (bit == 1 and dx < RADIUS) or (bit == 2 and dy < RADIUS):
                        self.graph.get(node, set()).discard(neighbor)
                        self.graph.get(neighbor, set()).discard(node)
        self.portals = []
        for line in lines[2 * RADIUS + 2 :]:
            x, y, name = line.split(maxsplit=2)
            if float(y) > 850 and "projectile" not in name and "particle" not in name:
                self.portals.append((float(x), float(y), name))

    def plan(self, start: tuple[int, int], p: "AgentPacket", lateral: int) -> None:
        nearby = [(start[0] + dx, start[1] + dy) for dx in range(-1, 2) for dy in range(-1, 2)]
        roots = [n for n in nearby if self.graph.get(n)]
        if not roots:
            self.waypoint = None
            self.target = None
            return
        root = min(roots, key=lambda n: (n[0] * SIZE - p.x) ** 2 + (n[1] * SIZE - p.y + 4) ** 2)
        frontier = [(0.0, root)]
        cost = {root: 0.0}
        parent = {}
        best = (-math.inf, root)
        portal = min(self.portals, key=lambda v: math.hypot(v[0] - p.x, v[1] - p.y), default=None)
        for _ in range(900):
            if not frontier:
                break
            distance, node = heapq.heappop(frontier)
            if distance != cost[node]:
                continue
            dx, dy = node[0] - root[0], node[1] - root[1]
            if portal:
                objective = (
                    -math.hypot(node[0] - portal[0] / SIZE, node[1] - (portal[1] - 4) / SIZE) * 2.4
                )
            elif p.y < 0 and p.x < 940:
                objective = 1.45 * dx + 0.16 * dy
            elif lateral:
                objective = 1.35 * dx * lateral - 0.14 * abs(dy)
            else:
                objective = 1.5 * dy + 0.08 * dx
            novelty = 5.0 / math.sqrt(1 + self.visits[node])
            score = objective + novelty - 0.75 * distance - min(10, self.visits[node] * 0.14)
            if node != root and score > best[0]:
                best = score, node
            for neighbor in sorted(self.graph.get(node, ())):
                weight = 1.15 if neighbor[1] < node[1] else 1.0
                weight += min(1.0, self.visits[neighbor] * 0.025)
                candidate = distance + weight
                if candidate < cost.get(neighbor, math.inf):
                    cost[neighbor] = candidate
                    parent[neighbor] = node
                    heapq.heappush(frontier, (candidate, neighbor))
        self.target = target = best[1]
        while target in parent and parent[target] != root:
            target = parent[target]
        self.waypoint = target if target != root else None

    def action(self, p: "AgentPacket", step: int, lateral: int = 0) -> np.ndarray:
        self.read()
        start = round(p.x / SIZE), round((p.y - 4) / SIZE)
        self.visits[start] += 1
        self.history.append((p.x, p.y))
        if step % 4 == 0 or self.waypoint is None:
            self.plan(start, p, lateral)
        dx, dy = (12.0, -8.0)
        if self.waypoint is not None:
            dx = self.waypoint[0] * SIZE - p.x
            dy = self.waypoint[1] * SIZE - p.y + 4
        move = 2 if dx > 2.5 else 1 if dx < -2.5 else 0
        ascent = dy < -4 or (move != 0 and p.rays[0 if move == 2 else 8] < 9 and dy < 5)
        vert = 1 if ascent else 2 if dy > 8 else 0
        if step >= self.recover_until and len(self.history) == self.history.maxlen:
            x, y = self.history[0]
            if math.hypot(p.x - x, p.y - y) < 6:
                self.recovery = self.rng.choice(((1, 1), (2, 1), (1, 0), (2, 0), (0, 0), (0, 2)))
                self.recover_until = step + self.rng.randint(6, 15)
        if step < self.recover_until:
            move, vert = self.recovery
        action = np.array([move, vert, 0, 0, 0, 0, 1, 0], dtype=np.int64)
        if p.enemies:
            enemy = p.enemies[0]
            bearing = round(math.atan2(enemy.dy, enemy.dx) * 24 / math.tau) % 24
            distance = math.hypot(enemy.dx, enemy.dy)
            ray = round(bearing * 16 / 24) % 16
            if distance < 110 and p.rays[ray] + 12 > distance:
                action[2:5] = bearing, 1, 1
        return action


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("seed", type=int)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--game-dir", type=Path)
    parser.add_argument("--workdir", type=Path)
    parser.add_argument("--video", action="store_true")
    parser.add_argument("--hybrid", action="store_true")
    parser.add_argument("--lateral-recovery", action="store_true")
    parser.add_argument("--limit", type=int, default=7200)
    parser.add_argument("--index", type=int, default=0)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    game, work = resolve_headless_paths(args.game_dir, args.workdir)
    params = HeadlessEnvParams(
        world="mines", fast=not args.video, overlay=args.video, action_repeat=4
    )
    env = open_headless(game, work, params, index=args.index)
    instance = env.game._instance
    if args.checkpoint is None or args.hybrid:
        source = work.parent / f"campaign-mod-{args.index}"
        shutil.copytree(instance.mod_source, source)
        agent_file = source / "files/agent/agent.lua"
        code = agent_file.read_text(encoding="utf-8")
        if "function A.sense(ctx)" not in code or "    local cx, cy = wx, wy - 4" not in code:
            msg = "The campaign survey needs the A.sense hook from the experiment branch."
            raise ValueError(msg)
        code = code.replace(
            "function A.sense(ctx)",
            Path(__file__).with_name("survey.lua").read_text(encoding="utf-8")
            + "\nfunction A.sense(ctx)",
            1,
        )
        code = code.replace(
            "    local cx, cy = wx, wy - 4",
            "    survey_navigation(player, wx, wy)\n    local cx, cy = wx, wy - 4",
            1,
        )
        agent_file.write_text(code, encoding="utf-8")
        instance.mod_source = source
    try:
        nav = Navigator(instance.game / "campaign_survey.txt", Random(args.seed))
        agent = (
            load_agent(args.checkpoint, env.observation_space, env.action_space)
            if args.checkpoint
            else None
        )
        obs, info = env.reset(seed=args.seed)
        p = info["telemetry"]
        reason = "limit"
        max_y = p.y
        entered_band = False
        arrival_frame = None
        progress_step = 0
        progress_y = p.y
        recovery_until = 0
        lateral = 0
        capture = (
            X11Recorder(*env.game.capture, args.output / "life.raw.mp4")
            if args.video
            else nullcontext()
        )
        with (
            (args.output / "trace.csv").open(
                "w", newline="", buffering=1, encoding="utf-8"
            ) as stream,
            capture,
        ):
            log = csv.writer(stream)
            log.writerow(
                (
                    "frame",
                    "x",
                    "y",
                    "hp",
                    "gold",
                    "biome",
                    "action",
                    "waypoint",
                    "target",
                    "portals",
                    "reason",
                )
            )
            for step in range(args.limit):
                if p.y > progress_y + 24:
                    progress_y, progress_step = p.y, step
                if (
                    args.hybrid
                    and p.y > 50
                    and step >= recovery_until
                    and step - progress_step > 180
                ):
                    progress_step = step
                    recovery_until = step + 100
                if args.lateral_recovery and p.y > 90 and step >= recovery_until:
                    lateral = 0
                    if step - progress_step > 300:
                        lateral = (1 if p.x < 1660 else -1) * (-1 if step // 550 % 3 == 2 else 1)
                        progress_step = step
                        recovery_until = step + 160
                if agent is None or (args.hybrid and step < recovery_until):
                    action = nav.action(p, step, lateral)
                else:
                    action = agent.act(obs, explore=True)
                previous = p
                obs, _, term, trunc, info = env.step(action)
                p = info["telemetry"]
                max_y = max(max_y, p.y)
                entered_band |= p.biome_id == 4
                jumped = math.hypot(p.x - previous.x, p.y - previous.y) >= 80
                if (
                    arrival_frame is None
                    and p.biome_id == 4
                    and p.hp > 0.04
                    and jumped
                    and previous.y >= 750
                ):
                    arrival_frame = p.steps
                    print(
                        "Mountain arrival", p.steps, p.x, p.y, p.hp, p.gold, nav.portals, flush=True
                    )
                    if not args.video:
                        reason = "mountain_teleport"
                if term or trunc:
                    reason = info["reason"]
                log.writerow(
                    (
                        p.steps,
                        p.x,
                        p.y,
                        p.hp,
                        p.gold,
                        p.biome_id,
                        action.tolist(),
                        nav.waypoint,
                        nav.target,
                        nav.portals,
                        reason,
                    )
                )
                if step % 250 == 0 or reason != "limit":
                    print(
                        args.seed,
                        p.steps,
                        p.x,
                        p.y,
                        p.hp,
                        p.biome_id,
                        nav.target,
                        nav.portals,
                        reason,
                        flush=True,
                    )
                if reason != "limit":
                    break
        summary = {
            "seed": info["seed"],
            "reset_seed": args.seed,
            "reason": reason,
            "return": p.episode_return,
            "length": p.steps,
            "max_y": max_y,
            "entered_band": entered_band,
            "arrival_frame": arrival_frame,
            "hp": p.hp,
            "x": p.x,
            "y": p.y,
        }
        (args.output / "result.json").write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf-8"
        )
        print(summary, flush=True)
    finally:
        env.close()


if __name__ == "__main__":
    run()
