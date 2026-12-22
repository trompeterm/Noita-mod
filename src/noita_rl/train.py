"""`noita-rl train`: train any registered agent on any registered env.

    uv run noita-rl train --agent ppo --env toy --steps 20000
    uv run noita-rl train --config configs/reinforce.toml --set agent_params.learning_rate=3e-4
    uv run noita-rl train --resume runs/<run>          # continue from its latest checkpoint
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", type=Path, help="Experiment TOML file (see configs/)")
    parser.add_argument("--agent", help="Agent name (see `noita-rl agents`); default ppo")
    parser.add_argument("--env", help="Environment: noita (live game, default) or toy (fast stand-in)")
    parser.add_argument("--steps", type=positive_int, help="Additional environment steps to train")
    parser.add_argument("--seed", type=int, help="Agent RNG seed (does not reseed Noita)")
    parser.add_argument("--checkpoint-every", type=positive_int, help="Steps between checkpoints")
    parser.add_argument("--num-envs", type=positive_int,
                        help="Parallel environments (Stable-Baselines3 agents; e.g. noita-headless instances)")
    parser.add_argument("--async-games", action="store_true", default=None,
                        help="Games don't wait for each other (ppo, a2c; not for the live game)")
    parser.add_argument("--local-envs", type=positive_int, default=None,
                        help="With --async-games: start this many of the --num-envs here; the others join from "
                             "other nodes with `noita-rl games`")
    parser.add_argument("--port", type=int, default=0, help="Port those other games connect to")
    parser.add_argument("--action-repeat", type=positive_int, help="Game frames per action (env_params.action_repeat)")
    parser.add_argument("--set", dest="overrides", action="append", default=[], metavar="KEY=VALUE",
                        help="Override any config value, e.g. agent_params.gamma=0.95 (repeatable)")
    parser.add_argument("--output", type=Path, help="New run directory (default: runs/<time>-<agent>-<env>)")
    parser.add_argument("--resume", type=Path, help="Continue a run directory or checkpoint (or an old PPO .zip)")
    parser.add_argument("--quiet", action="store_true", help="Don't print every episode")
    parser.set_defaults(func=run)


def build_config(args: argparse.Namespace):
    from noita_rl.training.config import ExperimentConfig

    config = ExperimentConfig.from_toml(args.config) if args.config else ExperimentConfig()
    data = config.to_dict()
    for key in ("agent", "env", "steps", "seed", "checkpoint_every", "num_envs", "async_games"):
        value = getattr(args, key, None)
        if value is not None:
            data[key] = value
    if args.action_repeat is not None:
        data["env_params"] = {**data["env_params"], "action_repeat": args.action_repeat}
    return ExperimentConfig.from_dict(data).with_overrides(args.overrides)


def run(args: argparse.Namespace) -> int:
    from noita_rl.agents import agent_class, load_agent, make_agent
    from noita_rl.envs import make_env, make_vec_env
    from noita_rl.training import Trainer

    config = build_config(args)
    if args.resume is None:
        agent_class(config.agent).resolve_config(config.agent_params)  # fail on typos before anything starts
    if config.num_envs > 1 and not agent_class(config.agent).owns_loop:
        raise SystemExit(f"num_envs > 1 needs a Stable-Baselines3 agent (ppo, a2c, dqn); {config.agent} "
                         "trains on one env")
    if config.async_games and not getattr(agent_class(config.agent), "on_policy", False):
        raise SystemExit(f"async_games needs ppo or a2c, not {config.agent}")
    output = args.output or Path("runs") / f"{datetime.now():%Y%m%d-%H%M%S}-{config.agent}-{config.env}"
    output.mkdir(parents=True, exist_ok=False)

    if config.async_games:
        from noita_rl.training.games import GamePool

        env = GamePool(config.env, config.env_params, config.num_envs, seed=config.seed,
                       local=args.local_envs, port=args.port)
        if env.get_attr("realtime")[0]:
            env.close()
            raise SystemExit("async_games can't use the live game: there is only one, in real time")
    elif config.num_envs > 1:
        env = make_vec_env(config.env, config.env_params, config.num_envs)
    else:
        env = make_env(config.env, config.env_params)
    try:
        if args.resume:
            agent = load_agent(args.resume, env.observation_space, env.action_space)
            if agent.name != config.agent:
                print(f"Resuming a {agent.name} agent (the checkpoint decides the algorithm).", flush=True)
            config.agent, config.agent_params = agent.name, agent.config
        else:
            agent = make_agent(config.agent, env.observation_space, env.action_space,
                               config.agent_params, config.seed)
    except BaseException:
        env.close()
        raise

    import signal

    def stop(signum, frame):  # Slurm (time limit, scancel) stops jobs with SIGTERM
        signal.signal(signal.SIGTERM, signal.SIG_IGN)  # a repeat must not interrupt the saving
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    trainer = Trainer(agent, env, output, steps=config.steps, checkpoint_every=config.checkpoint_every,
                      quiet=args.quiet)
    record = config.to_dict()
    record["agent_params"] = agent.config  # with defaults filled in
    record["resumed_from"] = str(args.resume) if args.resume else None
    buttons = env.get_attr("action_buttons")[0] if hasattr(env, "get_attr") else getattr(env.unwrapped, "action_buttons", ())
    record["actions"] = [sorted(b) for b in buttons]
    trainer.logger.write_config(record)
    envs = f"{config.num_envs} x {config.env}" if config.num_envs > 1 else config.env
    print(f"Training {agent.name} on {envs} for {config.steps} steps; output: {output.resolve()}", flush=True)
    if trainer.realtime:
        print("Ctrl+C saves the agent and releases controls. Noita stays open.", flush=True)
    return trainer.run()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_arguments(parser)
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
