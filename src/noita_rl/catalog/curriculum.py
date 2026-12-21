import random
from dataclasses import dataclass, field
from enum import StrEnum

from noita_rl.catalog.cave import SKILLS, Skill, build_cave
from noita_rl.catalog.nre3 import Room, decode, encode

HELDOUT_SEEDS = frozenset(range(9000, 9010))
SNAPSHOT_REUSE = 4
WINDOW = 50
FRONTIER_P = 0.35
REHEARSAL_P = 0.30
COMPOSE_P = 0.20


class MixKind(StrEnum):
    FRONTIER = "frontier"
    REHEARSAL = "rehearsal"
    COMPOSE = "compose"
    FAILURE = "failure"


class StartKind(StrEnum):
    LIVE = "live"
    FAILURE = "failure"


@dataclass(frozen=True)
class Assignment:
    skill: Skill
    second: Skill | None
    difficulty: int
    seed: int
    mix: MixKind
    start: StartKind
    room: Room
    blueprint: str
    snap_text: str | None = None


@dataclass
class Outcome:
    skill: Skill
    difficulty: int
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
    _state: dict[Skill, _SkillState] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self._state:
            self._state = {s: _SkillState() for s in SKILLS}

    def evaluate_seeds(self) -> tuple[int, ...]:
        return tuple(sorted(HELDOUT_SEEDS))

    def observe(self, outcome: Outcome) -> None:
        st = self._state[outcome.skill]
        st.visits += 1
        st.recent.append(outcome.success)
        st.recent = st.recent[-WINDOW * 3 :]
        if outcome.success and st.rate() >= 0.65 and st.difficulty < 3:
            st.difficulty += 1
            st.recent.clear()
        elif not outcome.success and st.rate() < 0.35 and st.difficulty > 0:
            st.difficulty -= 1
        if outcome.reason == "died" and outcome.snap_text:
            st.snapshots.append(_Snapshot(blueprint=outcome.blueprint, snap_text=outcome.snap_text))
            st.snapshots = st.snapshots[-20:]

    def _frontier(self) -> Skill:
        return min(SKILLS, key=lambda s: (self._state[s].rate(), self._state[s].visits))

    def _rehearsal(self, rng: random.Random) -> Skill:
        weights = [1.0 / (1 + self._state[s].visits) for s in SKILLS]
        return rng.choices(list(SKILLS), weights=weights, k=1)[0]

    def _take_snapshot(self, skill: Skill) -> _Snapshot | None:
        for snap in self._state[skill].snapshots:
            if snap.uses < SNAPSHOT_REUSE:
                snap.uses += 1
                return snap
        return None

    def sample(self, rng: random.Random) -> Assignment:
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


def curriculum_named(name: str) -> Curriculum | None:
    if name == "skills":
        return Curriculum()
    return None
