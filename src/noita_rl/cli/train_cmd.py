import os
import signal
from functools import partial
from pathlib import Path
from typing import Never

from noita_rl.agents import agent_class, load_agent
from noita_rl.cli.paths import RunKind, new_run, under_output
from noita_rl.game.session import open_headless, resolve_headless_paths
from noita_rl.settings import Settings
from noita_rl.training.games import GamePool
from noita_rl.training.trainer import Trainer


def _positive(name: str, value: int | None) -> None:
    if value is not None and value < 1:
        msg = f"{name} must be positive"
        raise ValueError(msg)


def _enforce_positive(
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


def build_settings(  # noqa: C901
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


def train(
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
        new_run(RunKind.TRAIN, settings.agent, suffix) if output is None else under_output(output)
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    game_dir, workdir = resolve_headless_paths(
        os.environ.get("NOITA_GAME_DIR"),
        os.environ.get("NOITA_WORKDIR"),
    )
    first = settings.seed * settings.num_envs
    games = GamePool(
        [
            partial(
                open_headless,
                game_dir,
                workdir,
                settings.headless,
                index=first + index,
                curriculum_config=settings.curriculum or None,
            )
            for index in range(settings.num_envs)
        ]
    )
    try:
        if resume:
            policy = load_agent(resume, games.observation_space, games.action_space)
            if policy.name != settings.agent:
                print(
                    f"Resuming a {policy.name} agent (the checkpoint decides the algorithm).",
                    flush=True,
                )
        else:
            policy = agent_class(settings.agent)(
                games.observation_space,
                games.action_space,
                settings.agent_params(),
                settings.seed,
            )
    except BaseException:
        games.close()
        raise

    def stop(_signum: int, _frame: object) -> Never:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    run_tags = {"run_name": settings.name} if settings.name else None
    trainer = Trainer(
        policy,
        games,
        out_dir,
        steps=settings.steps,
        checkpoint_every=settings.checkpoint_every,
        quiet=quiet,
        run_tags=run_tags,
    )
    record = settings.to_record(
        agent_config=policy.config, resumed_from=str(resume) if resume else None
    )
    record["actions"] = games.action_space.nvec.tolist()
    record["git"] = os.environ.get("NOITA_GIT", "")
    record["job"] = os.environ.get("NOITA_JOB", "")
    trainer.logger.write_config(record)
    envs = f"{settings.num_envs} parallel headless games" if settings.num_envs > 1 else "headless"
    print(
        f"Training {policy.name} on {envs} for {settings.steps} steps; output: {out_dir.resolve()}",
        flush=True,
    )
    print("Ctrl+C saves the agent and closes envs.", flush=True)
    return trainer.run()
