from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

import numpy as np

from noita_rl.catalog.nre3 import encode
from noita_rl.generator import MAX_SEED, TRACKS, make_room
from noita_rl.levels.compose import LevelTask, make_level
from noita_rl.levels.skills import SKILLS

if TYPE_CHECKING:
    from collections.abc import Callable

INFRA_REASONS = ("crash", "desync")
TASK_KEYS = (
    "track",
    "difficulty",
    "task_seed",
    "curriculum_version",
    "skill",
    "mix",
    "natural",
    "replay",
)


@dataclass(frozen=True)
class Task:
    track: str
    difficulty: float
    seed: int
    version: int = 0
    skill: str = ""
    mix: float = 0.0
    natural: float = 0.0
    mix_skills: tuple[tuple[str, float], ...] = ()
    replay: bool = False
    library: float = 0.0
    library_path: str = ""


def _draw(rng: np.random.Generator, mean: float, spread: float) -> float:
    return round(
        float(np.clip(rng.uniform(mean - spread, mean + spread) if spread > 0 else mean, 0.0, 1.0)),
        4,
    )


def sample_task(params: dict[str, Any], rng: np.random.Generator) -> Task:
    spread, version = float(params.get("spread", 0.0)), int(params.get("version", 0))
    if params["track"] != "skills":
        return Task(
            params["track"],
            _draw(rng, float(params["difficulty"]), spread),
            int(rng.integers(0, MAX_SEED + 1)),
            version,
        )
    skills: dict[str, float] = params["skills"]
    mastered: dict[str, float] = params.get("mastered", {})
    replay = bool(mastered) and (not skills or rng.random() < float(params.get("replay", 0.0)))
    if replay:
        skill = sorted(mastered)[int(rng.integers(len(mastered)))]
        difficulty = round(float(rng.uniform(0.3, mastered[skill])), 4)
    else:
        skill = sorted(skills)[int(rng.integers(len(skills)))]
        difficulty = _draw(rng, skills[skill], spread)
    mixable = params.get("mixable", {})
    return Task(
        "skills",
        difficulty,
        int(rng.integers(0, MAX_SEED + 1)),
        version,
        skill=skill,
        mix=float(params.get("mix", 0.0)),
        natural=float(params.get("natural", 0.0)),
        mix_skills=tuple(sorted((s, float(d)) for s, d in mixable.items() if s != skill)),
        replay=replay,
        library=float(params.get("library", 0.0)),
        library_path=str(params.get("library_path", "")),
    )


def make_task_blueprint(task: Task) -> str:
    if task.track != "skills":
        return encode(make_room(task.track, task.difficulty, task.seed))
    level = make_level(
        LevelTask(
            task.skill,
            task.difficulty,
            task.seed,
            mix=task.mix,
            mix_skills=task.mix_skills,
            natural=task.natural,
            library=task.library,
            library_path=task.library_path,
        )
    )
    return level.encode()


class Curriculum:
    name: ClassVar[str] = ""
    defaults: ClassVar[dict[str, Any]] = {"track": "movement", "difficulty": 0.0, "spread": 0.0}
    skill_defaults: ClassVar[dict[str, Any]] = {
        "skills": [],
        "mix": 0.0,
        "natural": 0.0,
        "library": 0.0,
        "library_path": "",
        "attempts": 1,
    }

    def __init__(self, **settings: object) -> None:
        defaults = dict(self.defaults)
        if settings.get("track", defaults.get("track")) == "skills":
            defaults = {**self.skill_defaults, **defaults}
        unknown = sorted(set(settings) - set(defaults))
        if unknown:
            msg = (
                f"Unknown {self.name} curriculum setting(s) {unknown}. "
                f"Valid: {', '.join(sorted(defaults))}"
            )
            raise ValueError(msg)
        self.settings = {**defaults, **settings}
        self.version = 0
        self.validate()

    def validate(self) -> None:
        track = self.settings["track"]
        if track not in TRACKS and track != "skills":
            msg = f"Unknown track {track!r}. Available: {', '.join(sorted([*TRACKS, 'skills']))}"
            raise ValueError(msg)
        for key in ("difficulty", "mix", "natural", "library"):
            if key in self.settings and not 0.0 <= float(self.settings[key]) <= 1.0:
                msg = f"curriculum {key} must be in [0, 1]"
                raise ValueError(msg)
        if float(self.settings["spread"]) < 0:
            msg = "curriculum spread must be >= 0"
            raise ValueError(msg)
        if track == "skills":
            skills = list(self.settings["skills"]) or ["jump"]
            unknown = [s for s in skills if s not in SKILLS]
            if unknown:
                msg = f"Unknown skills {unknown}. Available: {', '.join(SKILLS)}"
                raise ValueError(msg)
            self.settings["skills"] = skills
        if int(self.settings.get("attempts", 1)) < 1:
            msg = "curriculum attempts (tries per room) must be >= 1"
            raise ValueError(msg)

    def params(self) -> dict[str, Any]:
        out = {
            "track": self.settings["track"],
            "difficulty": float(self.settings["difficulty"]),
            "spread": float(self.settings["spread"]),
            "version": self.version,
        }
        if self.settings["track"] == "skills":
            d = float(self.settings["difficulty"])
            out.update(
                skills=dict.fromkeys(self.settings["skills"], d),
                mixable=dict.fromkeys(self.settings["skills"], d),
                mix=float(self.settings["mix"]),
                natural=float(self.settings["natural"]),
                library=float(self.settings["library"]),
                library_path=self.settings["library_path"],
                attempts=int(self.settings["attempts"]),
            )
        return out

    def observe(self, _info: dict[str, Any]) -> bool:
        return False

    def config(self) -> dict[str, Any]:
        return {"rule": self.name, **self.settings}


_RULES: dict[str, type[Curriculum]] = {}


def register_rule(name: str) -> "Callable[[type[Curriculum]], type[Curriculum]]":
    def decorator(cls: type[Curriculum]) -> type[Curriculum]:
        cls.name = name
        _RULES[name] = cls
        return cls

    return decorator


@register_rule("fixed")
class FixedCurriculum(Curriculum):
    pass


@register_rule("skill_ladder")
class SkillLadder(Curriculum):
    defaults: ClassVar[dict[str, Any]] = {
        "track": "skills",
        "order": ["jump", "fly", "hazard", "descend", "collect", "evade"],
        "start": 0.0,
        "step": 0.1,
        "window": 40,
        "promote": 0.75,
        "demote": 0.3,
        "unlock_at": 0.5,
        "max_active": 2,
        "mix_from": 0.6,
        "mix_max": 0.6,
        "natural_from": 0.5,
        "natural_max": 1.0,
        "replay": 0.15,
        "spread": 0.05,
        "library": 0.0,
        "library_path": "",
        "adapt": "attempts",
        "attempts": 5,
        "easy": 2,
        "master": 3,
    }

    def validate(self) -> None:
        s = self.settings
        if s["track"] != "skills":
            msg = "skill_ladder works on the skills track"
            raise ValueError(msg)
        unknown = [k for k in s["order"] if k not in SKILLS]
        if not s["order"] or unknown:
            msg = f"skill_ladder order: unknown skills {unknown}. Available: {', '.join(SKILLS)}"
            raise ValueError(msg)
        for key in (
            "start",
            "promote",
            "demote",
            "unlock_at",
            "mix_from",
            "mix_max",
            "natural_from",
            "natural_max",
            "replay",
            "library",
        ):
            if not 0.0 <= float(s[key]) <= 1.0:
                msg = f"skill_ladder {key} must be in [0, 1]"
                raise ValueError(msg)
        if not 0 < float(s["step"]) <= 1 or int(s["window"]) < 1 or int(s["max_active"]) < 1:
            msg = "skill_ladder needs step in (0, 1], window >= 1 and max_active >= 1"
            raise ValueError(msg)
        if float(s["demote"]) >= float(s["promote"]):
            msg = "skill_ladder demote must be below promote"
            raise ValueError(msg)
        if s["adapt"] not in ("attempts", "window"):
            msg = 'skill_ladder adapt must be "attempts" (per room) or "window" (per episodes)'
            raise ValueError(msg)
        if int(s["attempts"]) < 1 or int(s["easy"]) < 1 or int(s["master"]) < 1:
            msg = "skill_ladder needs attempts, easy and master >= 1"
            raise ValueError(msg)
        self.streak = dict.fromkeys(s["order"], 0)
        self.level = {k: float(s["start"]) for k in s["order"]}
        self.mastered: set[str] = set()
        self.results = {k: deque(maxlen=int(s["window"])) for k in s["order"]}

    def active(self) -> list[str]:
        out, order = [], self.settings["order"]
        for i, skill in enumerate(order):
            if skill in self.mastered:
                continue
            before = order[i - 1] if i else None
            if (
                before is None
                or before in self.mastered
                or self.level[before] >= self.settings["unlock_at"]
            ):
                out.append(skill)
            else:
                break
            if len(out) >= int(self.settings["max_active"]):
                break
        return out

    def progress(self) -> float:
        order = self.settings["order"]
        return sum(1.0 if k in self.mastered else self.level[k] for k in order) / len(order)

    def mixable(self) -> dict[str, float]:
        return {
            k: (1.0 if k in self.mastered else d)
            for k, d in self.level.items()
            if k in self.mastered or d >= self.settings["mix_from"]
        }

    def params(self) -> dict[str, Any]:
        s = self.settings
        mixable = self.mixable()
        others = max(1, len(s["order"]) - 1)
        span = max(1e-9, 1.0 - float(s["natural_from"]))
        natural = float(s["natural_max"]) * min(
            1.0, max(0.0, (self.progress() - float(s["natural_from"])) / span)
        )
        active = self.active()
        return {
            "track": "skills",
            "version": self.version,
            "spread": float(s["spread"]),
            "difficulty": round(sum(self.level[k] for k in active) / len(active), 4)
            if active
            else 1.0,
            "skills": {k: self.level[k] for k in active},
            "mastered": dict.fromkeys(sorted(self.mastered), 1.0),
            "mixable": mixable,
            "mix": round(float(s["mix_max"]) * min(1.0, max(0, len(mixable) - 1) / others), 4),
            "natural": round(natural, 4),
            "replay": float(s["replay"]),
            "progress": round(self.progress(), 4),
            "library": float(s["library"]),
            "library_path": s["library_path"],
            "attempts": int(s["attempts"]) if s["adapt"] == "attempts" else 1,
        }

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
            return False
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
        if not info.get("room_done"):
            return False
        s = self.settings
        step, easy = float(s["step"]), min(int(s["easy"]), int(s["attempts"]))
        if abs(drawn - self.level[skill]) > 2 * step + float(s["spread"]) + 1e-6:
            return False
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


def available_rules() -> list[str]:
    return sorted(_RULES)


def make_curriculum(config: dict[str, Any] | None) -> Curriculum | None:
    if not config:
        return None
    settings = dict(config)
    rule = settings.pop("rule", "fixed")
    if rule not in _RULES:
        msg = f"Unknown curriculum rule {rule!r}. Available: {', '.join(available_rules())}"
        raise ValueError(msg)
    return _RULES[rule](**settings)
