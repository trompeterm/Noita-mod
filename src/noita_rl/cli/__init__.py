import sys
from dataclasses import MISSING, fields
from pathlib import Path

from cyclopts import App

from noita_rl.agents import agent_class, available_agents
from noita_rl.cli.compare_cmd import compare
from noita_rl.cli.debug import dump_obs, headless, mlflow_import, record
from noita_rl.cli.evaluate_cmd import evaluate
from noita_rl.cli.ops import (
    mod_settings_export,
    mod_settings_show,
    mod_settings_sync,
    settings_install,
    settings_show,
)
from noita_rl.cli.play_cmd import play
from noita_rl.cli.train_cmd import train
from noita_rl.cli.verify_cmd import verify

app = App(name="noita-rl", help="Noita RL toolkit")
settings_app = App(name="settings", help="Toolkit paths and training defaults (NOITA_RL_*)")
mod_app = App(name="mod-settings", help="In-game mod_settings.bin")

app.command(settings_app)
app.command(mod_app)


@settings_app.command(name="show", help="Print resolved Settings (env + defaults).")
def cmd_settings_show() -> int:
    return settings_show()


@settings_app.command(help="Copy the mod folder into the local Noita mods directory.")
def install(
    source: Path | None = None,
    dest: Path | None = None,
    *,
    force: bool = False,
) -> int:
    return settings_install(source=source, dest=dest, force=force)


@mod_app.command(name="show", help="List noita_rl.* keys from mod_settings.bin.")
def cmd_mod_settings_show(path: Path | None = None) -> int:
    return mod_settings_show(path)


@mod_app.command(help="Write a saved course's rooms to JSON (for headless training).")
def export(
    slot: int = 1,
    out: Path | None = None,
    path: Path | None = None,
) -> int:
    return mod_settings_export(slot=slot, out=out, path=path)


@mod_app.command(
    help="Copy editor rooms and saved courses into JSON under game/rooms/ and game/courses/."
)
def sync(
    out: Path | None = None,
    courses_out: Path | None = None,
    path: Path | None = None,
    *,
    watch: bool = False,
    on_request: bool = False,
) -> int:
    return mod_settings_sync(
        out=out, courses_out=courses_out, path=path, watch=watch, on_request=on_request
    )


app.command(train)
app.command(evaluate)
app.command(play)
app.command(compare)
app.command(dump_obs)
app.command(record)
app.command(verify)
app.command(headless)
app.command(mlflow_import)


@app.command(help="List registered agents and their parameter defaults.")
def agents() -> int:
    for name in available_agents():
        cls = agent_class(name)
        print(name)
        if cls.Params is not None:
            for field in fields(cls.Params):
                if field.default is not MISSING:
                    default = field.default
                elif field.default_factory is not MISSING:
                    default = field.default_factory()
                else:
                    default = None
                print(f"{'':<12}{field.name} = {default!r}")
    print("Training: configs/ppo_mines.toml and noita-rl train --config ...")
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        result = app(argv)
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else 1
    return int(result) if result is not None else 0


if __name__ == "__main__":
    sys.exit(main())
