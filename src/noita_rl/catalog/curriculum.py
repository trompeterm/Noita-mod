from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

import numpy as np

from noita_rl.catalog.cave import (
    SKILLS,
    Skill,
    build_cave,
    build_detour,
    build_workshop_drill,
    placeholder,
)
from noita_rl.catalog.nre3 import Room, decode, encode
from noita_rl.curriculum import make_curriculum, make_task_blueprint, sample_task

if TYPE_CHECKING:
    import random

    from noita_rl.curriculum import Curriculum as RuleCurriculum
    from noita_rl.curriculum import Task

HELDOUT_SEEDS = frozenset(range(9000, 9010))
SNAPSHOT_REUSE = 4
WINDOW = 50
FRONTIER_P = 0.35
REHEARSAL_P = 0.30
COMPOSE_P = 0.20
PROMOTE_RATE = 0.65
DEMOTE_RATE = 0.35
MAX_DIFFICULTY = 3
DEFAULT_WORKSHOP_P = 0.12


class MixKind(StrEnum):
    COMBAT = "combat"
    FRONTIER = "frontier"
    REHEARSAL = "rehearsal"
    COMPOSE = "compose"
    FAILURE = "failure"


class StartKind(StrEnum):
    LIVE = "live"
    FAILURE = "failure"


@dataclass(frozen=True)
class Assignment:
    skill: Skill | str
    second: Skill | None
    difficulty: int | float
    seed: int
    mix: MixKind
    start: StartKind
    room: Room
    blueprint: str
    snap_text: str | None = None


@dataclass
class Outcome:
    skill: Skill | str
    difficulty: int | float
    seed: int
    mix: MixKind
    success: bool
    reason: str
    blueprint: str
    snap_text: str | None = None


@dataclass
class _Snapshot:
    blueprint: str
    snap_text: str
    uses: int = 0


@dataclass
class _SkillState:
    visits: int = 0
    recent: list[bool] = field(default_factory=list)
    difficulty: int = 0
    snapshots: list[_Snapshot] = field(default_factory=list)

    def rate(self) -> float:
        if not self.recent:
            return 0.0
        window = self.recent[-WINDOW:]
        return sum(window) / len(window)


@dataclass
class Curriculum:
    name: str = "skills"
    failure_p: float = 0.5
    workshop_p: float = DEFAULT_WORKSHOP_P
    held_out: bool = False
    detours: bool = False
    combat_p: float = 0.0
    combat_weights: tuple[int, int, int] = (1, 1, 1)
    _state: dict[Skill, _SkillState] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self._state:
            self._state = {s: _SkillState() for s in SKILLS}

    def evaluate_seeds(self) -> tuple[int, ...]:
        return tuple(sorted(HELDOUT_SEEDS))

    def observe(self, outcome: Outcome) -> None:
        if self.held_out or outcome.mix is MixKind.COMBAT:
            return
        st = self._state[outcome.skill]
        st.visits += 1
        st.recent.append(outcome.success)
        st.recent = st.recent[-WINDOW * 3 :]
        if outcome.success and st.rate() >= PROMOTE_RATE and st.difficulty < MAX_DIFFICULTY:
            st.difficulty += 1
            st.recent.clear()
        elif not outcome.success and st.rate() < DEMOTE_RATE and st.difficulty > 0:
            st.difficulty -= 1
        if outcome.reason == "died" and outcome.snap_text:
            st.snapshots.append(_Snapshot(blueprint=outcome.blueprint, snap_text=outcome.snap_text))
            st.snapshots = st.snapshots[-20:]

    def _frontier(self) -> Skill:
        return min(SKILLS, key=lambda s: (self._state[s].rate(), self._state[s].visits))

    def _rehearsal(self, rng: "random.Random") -> Skill:
        weights = [1.0 / (1 + self._state[s].visits) for s in SKILLS]
        return rng.choices(list(SKILLS), weights=weights, k=1)[0]

    def _take_snapshot(self, skill: Skill) -> _Snapshot | None:
        for snap in self._state[skill].snapshots:
            if snap.uses < SNAPSHOT_REUSE:
                snap.uses += 1
                return snap
        return None

    @staticmethod
    def _live_cave(skill: Skill, seed: int, difficulty: int, mix: MixKind) -> Assignment:
        room = build_cave(skill=skill, difficulty=difficulty, seed=seed)
        return Assignment(
            skill=skill,
            second=None,
            difficulty=difficulty,
            seed=seed,
            mix=mix,
            start=StartKind.LIVE,
            room=room,
            blueprint=encode(room),
        )

    def sample(self, rng: "random.Random") -> Assignment:
        if self.detours:
            seed = rng.randrange(9000)
            room = build_detour(seed=seed, left=bool(rng.getrandbits(1)))
            return Assignment(
                Skill.GAP, None, 0, seed, MixKind.REHEARSAL, StartKind.LIVE, room, encode(room)
            )
        if self.held_out:
            return self._live_cave(
                rng.choice(list(SKILLS)),
                rng.choice(self.evaluate_seeds()),
                rng.randint(0, MAX_DIFFICULTY),
                MixKind.REHEARSAL,
            )
        if self.combat_p > 0 and rng.random() < self.combat_p:
            seed = rng.randrange(9000)
            difficulty = rng.choices((1, 2, 3), weights=self.combat_weights)[0]
            return self._live_cave(Skill.ENEMIES, seed, difficulty, MixKind.COMBAT)
        return self._sample_skills(rng)

    def _sample_skills(self, rng: "random.Random") -> Assignment:
        if self.workshop_p > 0 and rng.random() < self.workshop_p:
            seed = rng.randrange(0, 9000)
            room = build_workshop_drill(difficulty=0, seed=seed)
            return Assignment(
                skill=Skill.GAP,
                second=None,
                difficulty=0,
                seed=seed,
                mix=MixKind.REHEARSAL,
                start=StartKind.LIVE,
                room=room,
                blueprint=encode(room),
            )
        roll = rng.random()
        second: Skill | None = None
        if roll < FRONTIER_P:
            mix, skill = MixKind.FRONTIER, self._frontier()
            difficulty = self._state[skill].difficulty
        elif roll < FRONTIER_P + REHEARSAL_P:
            mix, skill = MixKind.REHEARSAL, self._rehearsal(rng)
            difficulty = rng.randint(0, self._state[skill].difficulty)
        elif roll < FRONTIER_P + REHEARSAL_P + COMPOSE_P:
            mix = MixKind.COMPOSE
            skill, other = rng.sample(list(SKILLS), 2)
            if self._state[skill].rate() > 0 or self._state[other].rate() > 0:
                second = other
                difficulty = max(self._state[skill].difficulty, self._state[other].difficulty)
            else:
                mix, skill = MixKind.FRONTIER, self._frontier()
                difficulty = self._state[skill].difficulty
        else:
            mix, skill = MixKind.REHEARSAL, self._rehearsal(rng)
            difficulty = self._state[skill].difficulty

        seed = rng.randrange(0, 9000)
        start = StartKind.LIVE
        snap_text = None
        blueprint: str | None = None
        if mix is not MixKind.COMPOSE and rng.random() < self.failure_p:
            taken = self._take_snapshot(skill)
            if taken:
                blueprint, snap_text = taken.blueprint, taken.snap_text
                start, mix = StartKind.FAILURE, MixKind.FAILURE

        if blueprint is None:
            room = build_cave(skill=skill, difficulty=difficulty, seed=seed, second=second)
            blueprint = encode(room)
        else:
            room = decode(blueprint)

        return Assignment(
            skill=skill,
            second=second,
            difficulty=difficulty,
            seed=seed,
            mix=mix,
            start=start,
            room=room,
            blueprint=blueprint,
            snap_text=snap_text,
        )


class GeneratedCurriculum:
    def __init__(self, rule: "RuleCurriculum") -> None:
        self.rule = rule
        self._rng_params = rule.params()
        self._task: Task | None = None
        self._blueprint = ""
        self._tries = 0
        self._solved = False

    def sample(self, rng: "random.Random") -> Assignment:
        attempts = int(self._rng_params.get("attempts", 1))
        if self._task is None or self._solved or self._tries >= attempts:
            self._task = sample_task(
                self.rule.params(), np.random.default_rng(rng.randrange(2**31))
            )
            self._blueprint = make_task_blueprint(self._task)
            self._tries, self._solved = 0, False
        self._tries += 1
        task = self._task
        blueprint = self._blueprint
        if blueprint.startswith("NRL1;"):
            room = decode(placeholder())
            for record in blueprint.split(";"):
                if record.startswith("name "):
                    room.name = record.split(" ", 1)[1]
                    break
        else:
            room = decode(blueprint)
        return Assignment(
            skill=task.skill or task.track,
            second=None,
            difficulty=task.difficulty,
            seed=task.seed,
            mix=MixKind.FRONTIER,
            start=StartKind.LIVE,
            room=room,
            blueprint=blueprint,
        )

    def observe(self, outcome: Outcome) -> None:
        task = self._task
        if task is None:
            return
        attempts = int(self.rule.params().get("attempts", 1))
        self._solved = outcome.success
        done = self._solved or self._tries >= attempts
        self.rule.observe(
            {
                "track": task.track,
                "skill": task.skill,
                "difficulty": task.difficulty,
                "replay": task.replay,
                "is_success": outcome.success,
                "room_done": done,
                "room_solved": self._solved,
                "room_tries": self._tries,
            }
        )
        self._rng_params = self.rule.params()


def curriculum_named(name: str) -> Curriculum | GeneratedCurriculum | None:
    if name in {"skills", "detours"}:
        return Curriculum(name=name, detours=name == "detours")
    if name == "movement":
        rule = make_curriculum({"rule": "fixed", "track": "movement", "difficulty": 0.3})
        if rule is None:
            msg = "fixed movement curriculum is missing"
            raise RuntimeError(msg)
        return GeneratedCurriculum(rule)
    if name == "ladder":
        rule = make_curriculum({"rule": "skill_ladder"})
        if rule is None:
            msg = "skill_ladder curriculum is missing"
            raise RuntimeError(msg)
        return GeneratedCurriculum(rule)
    if name == "combat_focus":
        return Curriculum(name=name, combat_p=0.5)
    if name == "combat_weighted":
        return Curriculum(name=name, combat_p=0.5, combat_weights=(7, 2, 1))
    return None
