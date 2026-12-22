import os
import signal
from datetime import UTC, datetime
from pathlib import Path
from typing import Never

from noita_rl.agents import agent_class, load_agent
from noita_rl.cli.paths import RUNS_DIR, under_output
from noita_rl.game.session import open_headless, open_headless_vec, resolve_headless_paths
from noita_rl.settings import Settings
from noita_rl.training.trainer import Trainer


def _positive(name: str, value: int | None) -> None:
    if value is not None and value < 1:
        msg = f"{name} must be positive"
        raise ValueError(msg)


def _enforce_positive(  # noqa: PLR0913
    settings: Settings,
    *,
    steps: int | None,
    checkpoint_every: int | None,
    num_envs: int | None,
    action_repeat: int | None,
    render_threads: int | None,
    hidden: int | None,
) -> None:
    for name, value in (
        ("steps", steps or settings.steps),
        ("checkpoint_every", checkpoint_every or settings.checkpoint_every),
        ("num_envs", num_envs or settings.num_envs),
        ("action_repeat", action_repeat or settings.headless.action_repeat),
        ("render_threads", render_threads or settings.headless.render_threads),
    ):
        _positive(name, value)
    if hidden is not None:
        _positive("hidden", hidden)


def build_settings(  # noqa: C901, PLR0913
    *,
    config: Path | None = None,
    agent: str | None = None,
    steps: int | None = None,
    seed: int | None = None,
    checkpoint_every: int | None = None,
    num_envs: int | None = None,
    course: str | None = None,
    action_repeat: int | None = None,
    render_threads: int | None = None,
    fast: bool | None = None,
    learning_rate: float | None = None,
    gamma: float | None = None,
    hidden: int | None = None,
    resume: Path | None = None,
) -> Settings:
    settings = Settings.from_toml(config) if config else Settings()
    if agent is not None:
        settings.agent = agent
    if steps is not None:
        settings.steps = steps
    if seed is not None:
        settings.seed = seed
    if checkpoint_every is not None:
        settings.checkpoint_every = checkpoint_every
    if num_envs is not None:
        settings.num_envs = num_envs
    if course is not None:
        settings.headless.course = course
    if action_repeat is not None:
        settings.headless.action_repeat = action_repeat
    if render_threads is not None:
        settings.headless.render_threads = render_threads
    if fast is not None:
        settings.headless.fast = fast
    settings.apply_agent_overrides(
        learning_rate=learning_rate,
        gamma=gamma,
        hidden=hidden,
    )
    _enforce_positive(
        settings,
        steps=steps,
        checkpoint_every=checkpoint_every,
        num_envs=num_envs,
        action_repeat=action_repeat,
        render_threads=render_threads,
        hidden=hidden,
    )
    settings.validate_train()
    if resume is None:
        agent_class(settings.agent).resolve_config(settings.agent_params())
    return settings


def train(  # noqa: PLR0913
    *,
    config: Path | None = None,
    agent: str | None = None,
    steps: int | None = None,
    seed: int | None = None,
    checkpoint_every: int | None = None,
    num_envs: int | None = None,
    course: str | None = None,
    action_repeat: int | None = None,
    render_threads: int | None = None,
    fast: bool | None = None,
    learning_rate: float | None = None,
    gamma: float | None = None,
    hidden: int | None = None,
    output: Path | None = None,
    resume: Path | None = None,
    quiet: bool = False,
) -> int:
    settings = build_settings(
        config=config,
        agent=agent,
        steps=steps,
        seed=seed,
        checkpoint_every=checkpoint_every,
        num_envs=num_envs,
        course=course,
        action_repeat=action_repeat,
        render_threads=render_threads,
        fast=fast,
        learning_rate=learning_rate,
        gamma=gamma,
        hidden=hidden,
        resume=resume,
    )
    suffix = settings.name or "headless"
    out_dir = (
        RUNS_DIR / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{settings.agent}-{suffix}"
        if output is None
        else under_output(output)
    )
    out_dir.mkdir(parents=True, exist_ok=False)
    game_dir, workdir = resolve_headless_paths(
        os.environ.get("NOITA_GAME_DIR"),
        os.environ.get("NOITA_WORKDIR"),
    )
    if settings.num_envs > 1:
        gym_env = open_headless_vec(game_dir, workdir, settings.headless, settings.num_envs)
    else:
        gym_env = open_headless(game_dir, workdir, settings.headless)
    obs_space = getattr(gym_env, "single_observation_space", gym_env.observation_space)
    act_space = getattr(gym_env, "single_action_space", gym_env.action_space)
    try:
        if resume:
            policy = load_agent(resume, obs_space, act_space)
            if policy.name != settings.agent:
                print(
                    f"Resuming a {policy.name} agent (the checkpoint decides the algorithm).",
                    flush=True,
                )
        else:
            policy = agent_class(settings.agent)(
                obs_space,
                act_space,
                settings.agent_params(),
                settings.seed,
            )
    except BaseException:
        gym_env.close()
        raise

    def stop(_signum: int, _frame: object) -> Never:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    run_tags = {"run_name": settings.name} if settings.name else None
    trainer = Trainer(
        policy,
        gym_env,
        out_dir,
        steps=settings.steps,
        checkpoint_every=settings.checkpoint_every,
        quiet=quiet,
        run_tags=run_tags,
    )
    record = settings.to_record(
        agent_config=policy.config, resumed_from=str(resume) if resume else None
    )
    if settings.num_envs > 1:
        space = gym_env.get_attr("action_space")[0]
    else:
        space = gym_env.unwrapped.action_space
    record["actions"] = space.nvec.tolist()
    trainer.logger.write_config(record)
    envs = f"{settings.num_envs} parallel headless games" if settings.num_envs > 1 else "headless"
    print(
        f"Training {policy.name} on {envs} for {settings.steps} steps; output: {out_dir.resolve()}",
        flush=True,
    )
    print("Ctrl+C saves the agent and closes envs.", flush=True)
    return trainer.run()
