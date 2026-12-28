import tomllib
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any, Self

from pydantic import Field, PrivateAttr
from pydantic_settings import BaseSettings, SettingsConfigDict

from noita_rl.agents import agent_class
from noita_rl.agents.params import DreamerParams, PpoParams
from noita_rl.env_params import HeadlessEnvParams

NOITA_DIR = Path("C:/Program Files (x86)/Steam/steamapps/common/Noita")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NOITA_RL_", extra="forbid")

    noita_exe: Path = NOITA_DIR / "noita.exe"
    mod_source: Path = Field(
        default_factory=lambda: Path(__file__).resolve().parents[2] / "game" / "mod"
    )
    mod_install: Path = NOITA_DIR / "mods" / "noita_rl"
    window_title: str = "Noita"
    launch_timeout_s: float = 90.0
    step_timeout_s: float = 5.0
    frame_wait_s: float = 0.05

    agent: str = "ppo"
    steps: int = 50_000
    seed: int = 0
    checkpoint_every: int = 5_000
    num_envs: int = 1
    name: str = ""
    headless: HeadlessEnvParams = Field(default_factory=HeadlessEnvParams)
    ppo: PpoParams = Field(default_factory=PpoParams)
    dreamer: DreamerParams = Field(default_factory=DreamerParams)
    curriculum: dict[str, Any] = Field(default_factory=dict)

    _agent_mapping: dict[str, Any] = PrivateAttr(default_factory=dict)

    def validate_train(self) -> None:
        for key in ("steps", "checkpoint_every", "num_envs"):
            value = getattr(self, key)
            if not isinstance(value, int) or value < 1:
                msg = f"{key} must be a positive integer"
                raise ValueError(msg)

    def agent_params(self) -> dict[str, Any]:
        cls = agent_class(self.agent)
        if cls.Params is None:
            if self._agent_mapping:
                msg = f"Agent {self.agent!r} accepts no parameters"
                raise ValueError(msg)
            return {}
        return cls.Params.from_mapping(self._agent_mapping).to_dict()

    def apply_agent_overrides(self, **overrides: float | bool | str | None) -> None:
        cls = agent_class(self.agent)
        if cls.Params is None:
            return
        params = cls.Params.from_mapping(self._agent_mapping)
        known = {f.name for f in fields(cls.Params)}
        for key, value in overrides.items():
            if value is not None and key in known:
                setattr(params, key, value)
        self._agent_mapping = params.to_dict()
        if isinstance(params, PpoParams):
            self.ppo = params
        elif isinstance(params, DreamerParams):
            self.dreamer = params

    def to_record(
        self, *, agent_config: dict[str, Any], resumed_from: str | None = None
    ) -> dict[str, Any]:
        data = self.model_dump(mode="json")
        data["kind"] = "train"
        data["headless"] = asdict(self.headless)
        data["ppo"] = asdict(self.ppo)
        data["dreamer"] = asdict(self.dreamer)
        data["agent_params"] = agent_config
        data["resumed_from"] = resumed_from
        return data

    @classmethod
    def from_toml(cls, path: Path) -> Self:
        with Path(path).open("rb") as file:
            return cls.from_mapping(tomllib.load(file))

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> Self:
        agent_name = str(data.get("agent") or "ppo")
        unknown = sorted(set(data) - set(cls.model_fields) - {agent_name})
        if unknown:
            msg = f"Unknown config key(s) {unknown}"
            raise ValueError(msg)
        known = set(cls.model_fields) - {"headless", "ppo", "dreamer", "curriculum"}
        headless_block = data.get("headless")
        if not isinstance(headless_block, dict):
            msg = "config needs a [headless] table"
            raise TypeError(msg)
        headless = HeadlessEnvParams.from_mapping(headless_block)
        agent_block = data.get(agent_name)
        if not isinstance(agent_block, dict):
            agent_block = {}
        ppo = (
            PpoParams.from_mapping(agent_block)
            if agent_name == "ppo"
            else PpoParams.from_mapping(data.get("ppo") or {})
        )
        dreamer = (
            DreamerParams.from_mapping(agent_block)
            if agent_name == "dreamer"
            else DreamerParams.from_mapping(data.get("dreamer") or {})
        )
        curriculum_block = data.get("curriculum") or {}
        if not isinstance(curriculum_block, dict):
            msg = "curriculum must be a table"
            raise TypeError(msg)
        settings = cls(
            **{k: v for k, v in data.items() if k in known},
            headless=headless,
            ppo=ppo,
            dreamer=dreamer,
            curriculum=dict(curriculum_block),
        )
        settings._agent_mapping = dict(agent_block)
        settings.validate_train()
        settings.agent_params()
        return settings
