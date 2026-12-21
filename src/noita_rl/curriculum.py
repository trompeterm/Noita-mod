"""The curriculum slot: which room each training episode plays.

Two halves, because envs run in their own processes (SubprocVecEnv):

* A **rule** (Curriculum) lives in the training process. It sees every finished episode
  (`observe`) and owns the sampling parameters (`params`): track, mean difficulty, spread,
  and a version number that goes up whenever they change. Rules differ only in how they
  update the parameters; `fixed` never does, which makes it the baseline.
* A **sampler** (CurriculumEnv) wraps each env. Every reset (including SB3's automatic
  ones) it draws a task from the current parameters, generates the room and loads it into
  the running game. Every step's info carries the task, so the episode log knows what was
  played. The trainer pushes new parameters with `set_curriculum`.

Two tracks:

* ``movement``: make_room(track, difficulty, seed) (noita_rl.generator), 32 x 20 editor rooms.
* ``skills``: levels composed by noita_rl.levels (make_level): each task has a focus skill
  (jump, fly, hazard, descend, collect, evade, survive, combat), a difficulty, a mix of skills
  already learned, and a naturalness from editor-like box to cave. Needs an env that loads
  levels (noita-headless, or toy for the movement skills).

Difficulty is drawn uniformly from [mean - spread, mean + spread], clipped to [0, 1]. Each
env's random generator is seeded from (experiment seed, env index), so runs repeat their
task sequence (for a given sequence of parameters).

Config (TOML):

    [curriculum]                    [curriculum]
    rule = "fixed"                  rule = "skill_ladder"      # adaptive, see SkillLadder
    track = "movement"              order = ["jump", "fly", "hazard", "descend", "collect", "evade"]
    difficulty = 0.3
    spread = 0.0                    # or the fixed rule on skills:
                                    # rule = "fixed"; track = "skills"; skills = ["jump", "fly"]
                                    # difficulty = 0.4; mix = 0.3; natural = 0.2
"""

from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import gymnasium as gym
import numpy as np

from noita_rl.generator import MAX_SEED, TRACKS, make_room

INFRA_REASONS = ("crash", "desync")  # the game failed, not the agent: not evidence for a rule
TASK_KEYS = ("track", "difficulty", "task_seed", "curriculum_version", "skill", "mix", "natural", "replay")
STATE_FILE = "curriculum.json"


@dataclass(frozen=True)
class Task:
    track: str
    difficulty: float
    seed: int
    version: int = 0  # of the parameters it was drawn under (they may change mid-episode)
    # The skills track:
    skill: str = ""
    mix: float = 0.0
    natural: float = 0.0
    mix_skills: tuple[tuple[str, float], ...] = ()
    replay: bool = False  # drawn to revisit a mastered skill (not evidence for its level)
    library: float = 0.0
    library_path: str = ""


def _draw(rng: np.random.Generator, mean: float, spread: float) -> float:
    return round(float(np.clip(rng.uniform(mean - spread, mean + spread) if spread > 0 else mean, 0.0, 1.0)), 4)


def sample_task(params: dict[str, Any], rng: np.random.Generator) -> Task:
    spread, version = float(params.get("spread", 0.0)), int(params.get("version", 0))
    if params["track"] != "skills":
        return Task(params["track"], _draw(rng, float(params["difficulty"]), spread),
                    int(rng.integers(0, MAX_SEED + 1)), version)
    skills: dict[str, float] = params["skills"]
    mastered: dict[str, float] = params.get("mastered", {})
    replay = bool(mastered) and (not skills or rng.random() < float(params.get("replay", 0.0)))
    if replay:  # revisit a mastered skill anywhere on its scale, so it isn't forgotten
        skill = sorted(mastered)[int(rng.integers(len(mastered)))]
        difficulty = round(float(rng.uniform(0.3, mastered[skill])), 4)
    else:
        skill = sorted(skills)[int(rng.integers(len(skills)))]
        difficulty = _draw(rng, skills[skill], spread)
    mixable = params.get("mixable", {})
    return Task("skills", difficulty, int(rng.integers(0, MAX_SEED + 1)), version, skill=skill,
                mix=float(params.get("mix", 0.0)), natural=float(params.get("natural", 0.0)),
                mix_skills=tuple(sorted((s, float(d)) for s, d in mixable.items() if s != skill)),
                replay=replay, library=float(params.get("library", 0.0)),
                library_path=str(params.get("library_path", "")))


def make_task_room(task: Task):
    """The room for a task: a provision.Room (movement) or a levels.Level (skills)."""
    if task.track != "skills":
        return make_room(task.track, task.difficulty, task.seed)
    from noita_rl.levels.compose import LevelTask, make_level

    return make_level(LevelTask(task.skill, task.difficulty, task.seed, mix=task.mix, mix_skills=task.mix_skills,
                                natural=task.natural, library=task.library, library_path=task.library_path))


_RULES: dict[str, type[Curriculum]] = {}


def register_rule(name: str):
    def decorator(cls):
        cls.name = name
        _RULES[name] = cls
        return cls

    return decorator


class Curriculum:
    """A rule: owns the sampling parameters and may change them as episodes finish."""

    name: ClassVar[str] = ""
    #: Every setting this rule takes, with defaults (config keys besides "rule").
    defaults: ClassVar[dict[str, Any]] = {"track": "movement", "difficulty": 0.0, "spread": 0.0}
    #: More settings a rule takes on the skills track.
    skill_defaults: ClassVar[dict[str, Any]] = {"skills": [], "mix": 0.0, "natural": 0.0,
                                                "library": 0.0, "library_path": "", "attempts": 1}

    def __init__(self, **settings: Any) -> None:
        defaults = dict(self.defaults)
        if settings.get("track", defaults.get("track")) == "skills":
            defaults = {**self.skill_defaults, **defaults}
        unknown = sorted(set(settings) - set(defaults))
        if unknown:
            raise ValueError(f"Unknown {self.name} curriculum setting(s) {unknown}. "
                             f"Valid: {', '.join(sorted(defaults))}")
        self.settings = {**defaults, **settings}
        self.version = 0
        self.validate()

    def validate(self) -> None:
        track = self.settings["track"]
        if track not in TRACKS and track != "skills":
            raise ValueError(f"Unknown track {track!r}. Available: {', '.join(sorted([*TRACKS, 'skills']))}")
        for key in ("difficulty", "mix", "natural", "library"):
            if key in self.settings and not 0.0 <= float(self.settings[key]) <= 1.0:
                raise ValueError(f"curriculum {key} must be in [0, 1]")
        if float(self.settings["spread"]) < 0:
            raise ValueError("curriculum spread must be >= 0")
        if track == "skills":
            from noita_rl.levels.skills import SKILLS

            skills = list(self.settings["skills"]) or ["jump"]
            unknown = [s for s in skills if s not in SKILLS]
            if unknown:
                raise ValueError(f"Unknown skills {unknown}. Available: {', '.join(SKILLS)}")
            self.settings["skills"] = skills
        if int(self.settings.get("attempts", 1)) < 1:
            raise ValueError("curriculum attempts (tries per room) must be >= 1")

    def params(self) -> dict[str, Any]:
        """What the samplers draw from now."""
        out = {"track": self.settings["track"], "difficulty": float(self.settings["difficulty"]),
               "spread": float(self.settings["spread"]), "version": self.version}
        if self.settings["track"] == "skills":
            d = float(self.settings["difficulty"])
            out.update(skills={s: d for s in self.settings["skills"]}, mixable={s: d for s in self.settings["skills"]},
                       mix=float(self.settings["mix"]), natural=float(self.settings["natural"]),
                       library=float(self.settings["library"]), library_path=self.settings["library_path"],
                       attempts=int(self.settings["attempts"]))
        return out

    def observe(self, info: dict[str, Any]) -> bool:
        """A finished episode (its last info, task included). Return True if params changed."""
        return False

    def config(self) -> dict[str, Any]:
        return {"rule": self.name, **self.settings}

    # What a resumed run needs to carry on where this one stopped (adaptive rules).
    def state(self) -> dict[str, Any]:
        return {"rule": self.name, "version": self.version}

    def load_state(self, state: dict[str, Any]) -> None:
        if state.get("rule") != self.name:
            raise ValueError(f"Curriculum state is for rule {state.get('rule')!r}, not {self.name!r}")
        self.version = int(state.get("version", 0))

    def save_state(self, directory: Path) -> None:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / STATE_FILE).write_text(json.dumps(self.state(), indent=1) + "\n", encoding="utf-8")


@register_rule("fixed")
class FixedCurriculum(Curriculum):
    """The baseline: always the same distribution (one difficulty, or a fixed range)."""


@register_rule("skill_ladder")
class SkillLadder(Curriculum):
    """Teach skills one after another, then mix them, then make the levels natural.

    Every skill in `order` has its own difficulty, starting at `start`. A skill is trained
    once the one before it reaches `unlock_at` (at most `max_active` unmastered skills at a
    time). Every `window` episodes of a skill at its current difficulty, the success rate
    decides: at least `promote` raises the difficulty by `step` (or, at 1.0, marks the skill
    mastered); at most `demote` lowers it by step / 2.

    As skills reach `mix_from` they join the mix: levels of other skills then contain their
    segments, gold and enemies, `mix` rising to `mix_max` as more skills join. Naturalness
    rises from 0 once the mean progress over all skills passes `natural_from`, reaching
    `natural_max` when every skill is mastered. Mastered skills come back as replays with
    probability `replay` (they don't change any difficulty). Once all are mastered, every
    level is a replay at full mix and naturalness: the last stage before the real world.

    Episodes count toward a skill only if drawn at its current difficulty (within spread),
    so levels sampled before a change never move the new level.

    With adapt = "attempts" (the default) the difficulty follows each room instead of a
    window of episodes: a room is retried until it is solved or `attempts` tries are used
    (CurriculumEnv), and then the next room of that skill is harder or easier. Solved in at
    most `easy` tries: +step (+step/2 on the last of those tries); solved later: no change;
    not solved: -step. A skill is mastered after `master` rooms in a row at 1.0 each solved
    in at most `easy` tries.
    """

    defaults: ClassVar[dict[str, Any]] = {
        "track": "skills", "order": ["jump", "fly", "hazard", "descend", "collect", "evade"],
        "start": 0.0, "step": 0.1, "window": 40, "promote": 0.75, "demote": 0.3, "unlock_at": 0.5,
        "max_active": 2, "mix_from": 0.6, "mix_max": 0.6, "natural_from": 0.5, "natural_max": 1.0,
        "replay": 0.15, "spread": 0.05, "library": 0.0, "library_path": "",
        "adapt": "attempts", "attempts": 5, "easy": 2, "master": 3,
    }

    def validate(self) -> None:
        from noita_rl.levels.skills import SKILLS

        s = self.settings
        if s["track"] != "skills":
            raise ValueError("skill_ladder works on the skills track")
        unknown = [k for k in s["order"] if k not in SKILLS]
        if not s["order"] or unknown:
            raise ValueError(f"skill_ladder order: unknown skills {unknown}. Available: {', '.join(SKILLS)}")
        for key in ("start", "promote", "demote", "unlock_at", "mix_from", "mix_max", "natural_from",
                    "natural_max", "replay", "library"):
            if not 0.0 <= float(s[key]) <= 1.0:
                raise ValueError(f"skill_ladder {key} must be in [0, 1]")
        if not 0 < float(s["step"]) <= 1 or int(s["window"]) < 1 or int(s["max_active"]) < 1:
            raise ValueError("skill_ladder needs step in (0, 1], window >= 1 and max_active >= 1")
        if float(s["demote"]) >= float(s["promote"]):
            raise ValueError("skill_ladder demote must be below promote")
        if s["adapt"] not in ("attempts", "window"):
            raise ValueError('skill_ladder adapt must be "attempts" (per room) or "window" (per episodes)')
        if int(s["attempts"]) < 1 or int(s["easy"]) < 1 or int(s["master"]) < 1:
            raise ValueError("skill_ladder needs attempts, easy and master >= 1")
        self.streak = {k: 0 for k in s["order"]}
        self.level = {k: float(s["start"]) for k in s["order"]}
        self.mastered: set[str] = set()
        self.results = {k: deque(maxlen=int(s["window"])) for k in s["order"]}

    # ----- where the ladder stands -------------------------------------------------------

    def active(self) -> list[str]:
        """Skills being trained now: unlocked and not yet mastered."""
        out, order = [], self.settings["order"]
        for i, skill in enumerate(order):
            if skill in self.mastered:
                continue
            before = order[i - 1] if i else None
            if before is None or before in self.mastered or self.level[before] >= self.settings["unlock_at"]:
                out.append(skill)
            else:
                break  # skills unlock in order
            if len(out) >= int(self.settings["max_active"]):
                break
        return out

    def progress(self) -> float:
        """0..1 over all skills (a mastered skill counts as 1)."""
        order = self.settings["order"]
        return sum(1.0 if k in self.mastered else self.level[k] for k in order) / len(order)

    def mixable(self) -> dict[str, float]:
        return {k: (1.0 if k in self.mastered else d) for k, d in self.level.items()
                if k in self.mastered or d >= self.settings["mix_from"]}

    def params(self) -> dict[str, Any]:
        s = self.settings
        mixable = self.mixable()
        others = max(1, len(s["order"]) - 1)
        span = max(1e-9, 1.0 - float(s["natural_from"]))
        natural = float(s["natural_max"]) * min(1.0, max(0.0, (self.progress() - float(s["natural_from"])) / span))
        active = self.active()
        return {
            "track": "skills", "version": self.version, "spread": float(s["spread"]),
            "difficulty": round(sum(self.level[k] for k in active) / len(active), 4) if active else 1.0,
            "skills": {k: self.level[k] for k in active},
            "mastered": {k: 1.0 for k in sorted(self.mastered)},
            "mixable": mixable, "mix": round(float(s["mix_max"]) * min(1.0, max(0, len(mixable) - 1) / others), 4),
            "natural": round(natural, 4), "replay": float(s["replay"]), "progress": round(self.progress(), 4),
            "library": float(s["library"]), "library_path": s["library_path"],
            "attempts": int(s["attempts"]) if s["adapt"] == "attempts" else 1,
        }

    # ----- learning from episodes --------------------------------------------------------

    def observe(self, info: dict[str, Any]) -> bool:
        skill = info.get("skill")
        if info.get("track") != "skills" or info.get("replay") or skill not in self.active():
            return False
        try:
            drawn = float(info.get("difficulty"))
        except (TypeError, ValueError):
            return False
        if self.settings["adapt"] == "attempts":
            return self._observe_room(skill, drawn, info)
        if abs(drawn - self.level[skill]) > float(self.settings["spread"]) + 1e-6:
            return False  # sampled before the last change
        results = self.results[skill]
        results.append(bool(info.get("is_success")))
        if len(results) < results.maxlen:
            return False
        rate = sum(results) / len(results)
        step = float(self.settings["step"])
        changed = False
        if rate >= float(self.settings["promote"]):
            if self.level[skill] >= 1.0 - 1e-9:
                self.mastered.add(skill)
            else:
                self.level[skill] = round(min(1.0, self.level[skill] + step), 4)
            changed = True
        elif rate <= float(self.settings["demote"]) and self.level[skill] > 0:
            self.level[skill] = round(max(0.0, self.level[skill] - step / 2), 4)
            changed = True
        results.clear()
        if changed:
            self.version += 1
        return changed

    def _observe_room(self, skill: str, drawn: float, info: dict[str, Any]) -> bool:
        """adapt = "attempts": a finished room (solved, or out of tries) moves its skill."""
        if not info.get("room_done"):
            return False  # another try of the same room comes next
        s = self.settings
        step, easy = float(s["step"]), min(int(s["easy"]), int(s["attempts"]))
        if abs(drawn - self.level[skill]) > 2 * step + float(s["spread"]) + 1e-6:
            return False  # drawn long before the last changes (another env's old room)
        tries, solved = int(info.get("room_tries", 1)), bool(info.get("room_solved"))
        before = (self.level[skill], skill in self.mastered)
        if solved and tries <= easy:
            if self.level[skill] >= 1.0 - 1e-9:
                self.streak[skill] += 1
                if self.streak[skill] >= int(s["master"]):
                    self.mastered.add(skill)
            delta = step if tries < easy or easy == 1 else step / 2
            self.level[skill] = round(min(1.0, self.level[skill] + delta), 4)
        else:
            self.streak[skill] = 0
            if not solved:
                self.level[skill] = round(max(0.0, self.level[skill] - step), 4)
        changed = (self.level[skill], skill in self.mastered) != before
        if changed:
            self.version += 1
        return changed

    def state(self) -> dict[str, Any]:
        return {**super().state(), "level": dict(self.level), "mastered": sorted(self.mastered),
                "results": {k: list(v) for k, v in self.results.items()}, "streak": dict(self.streak)}

    def load_state(self, state: dict[str, Any]) -> None:
        super().load_state(state)
        for skill, value in state.get("level", {}).items():
            if skill in self.level:
                self.level[skill] = float(value)
        self.mastered = {k for k in state.get("mastered", []) if k in self.level}
        for skill, value in state.get("streak", {}).items():
            if skill in self.streak:
                self.streak[skill] = int(value)
        for skill, values in state.get("results", {}).items():
            if skill in self.results:
                self.results[skill].clear()
                self.results[skill].extend(bool(v) for v in values)


def available_rules() -> list[str]:
    return sorted(_RULES)


def make_curriculum(config: dict[str, Any] | None) -> Curriculum | None:
    """A rule from a [curriculum] table; None for an empty table (train on the course)."""
    if not config:
        return None
    settings = dict(config)
    rule = settings.pop("rule", "fixed")
    if rule not in _RULES:
        raise ValueError(f"Unknown curriculum rule {rule!r}. Available: {', '.join(available_rules())}")
    return _RULES[rule](**settings)


def load_curriculum_state(curriculum: Curriculum, checkpoint: Path) -> bool:
    """Restore a rule's state saved next to an agent checkpoint (a run directory works too)."""
    for path in (Path(checkpoint) / STATE_FILE, Path(checkpoint) / "latest" / STATE_FILE):
        if path.is_file():
            curriculum.load_state(json.loads(path.read_text(encoding="utf-8")))
            return True
    return False


def flat_params(params: dict[str, Any]) -> dict[str, float]:
    """Numeric parameters for metrics.csv: nested tables become curriculum/<key>/<name>."""
    out: dict[str, float] = {}
    for key, value in params.items():
        if isinstance(value, bool) or key in ("track", "library_path"):
            continue
        if isinstance(value, (int, float)):
            out[f"curriculum/{key}"] = value
        elif isinstance(value, dict):
            for name, inner in value.items():
                if isinstance(inner, (int, float)):
                    out[f"curriculum/{key}/{name}"] = inner
    return out


class CurriculumEnv(gym.Wrapper):
    """Plays a freshly generated room every episode (needs an env that loads rooms:
    noita-headless, or toy). See the module docstring."""

    def __init__(self, env: gym.Env, params: dict[str, Any], seed: int = 0, index: int = 0) -> None:
        super().__init__(env)
        if not hasattr(env.unwrapped, "room_names"):
            raise ValueError("A curriculum needs an env that can load new rooms (noita-headless or toy)")
        self.rng = np.random.default_rng([seed, index])
        self.curriculum_params = dict(params)
        self.task: Task | None = None
        self.room = None  # the room being played, and how many tries it has had
        self.tries, self.solved = 0, False

    def set_curriculum(self, params: dict[str, Any]) -> None:
        """Called by the trainer (VecEnv.env_method) when the rule changes the parameters."""
        self.curriculum_params = dict(params)

    def _stamp(self, info: dict[str, Any]) -> dict[str, Any]:
        t = self.task
        info.update(track=t.track, difficulty=t.difficulty, task_seed=t.seed, curriculum_version=t.version)
        if t.track == "skills":
            info.update(skill=t.skill, mix=t.mix, natural=t.natural, replay=t.replay)
        info["room_try"] = self.tries
        return info

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        if options and ("blueprint" in options or "room" in options):
            self.task = None  # an explicit room (evaluation): no task
            return self.env.reset(seed=seed, options=options)
        attempts = int(self.curriculum_params.get("attempts", 1))
        if self.task is None or self.room is None or self.solved or self.tries >= attempts:
            self.task = sample_task(self.curriculum_params, self.rng)
            self.room = make_task_room(self.task)
            self.tries, self.solved = 0, False
        self.tries += 1  # a failed room is tried again, up to `attempts` times
        obs, info = self.env.reset(seed=seed, options={"room": 1, "blueprint": self.room})
        return obs, self._stamp(info)

    def step(self, action):
        obs, reward, terminated, truncated, info = self.env.step(action)
        if not self.task:
            return obs, reward, terminated, truncated, info
        info = self._stamp(info)
        if terminated or truncated:
            self.solved = bool(info.get("is_success"))
            done = self.solved or self.tries >= int(self.curriculum_params.get("attempts", 1))
            info.update(room_done=done, room_solved=self.solved, room_tries=self.tries)
        return obs, reward, terminated, truncated, info
