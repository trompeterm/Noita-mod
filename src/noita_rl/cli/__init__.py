import sys
from dataclasses import MISSING, fields
from pathlib import Path

from cyclopts import App

from noita_rl.agents import agent_class, available_agents
from noita_rl.cli.benchmark_cmd import benchmark
from noita_rl.cli.compare_cmd import compare
from noita_rl.cli.debug import dump_obs, dump_obs_all, headless, mlflow_import, record
from noita_rl.cli.evaluate_cmd import evaluate
from noita_rl.cli.level_cmd import level_app
from noita_rl.cli.map_cmd import map_world
from noita_rl.cli.ops import (
    mod_settings_export,
    mod_settings_show,
    mod_settings_sync,
    settings_install,
    settings_show,
)
from noita_rl.cli.play_cmd import play
from noita_rl.cli.replay_cmd import replay
from noita_rl.cli.rooms import ENCODE_NAMES
from noita_rl.cli.rooms import bank_cmd as room_bank
from noita_rl.cli.rooms import encode_room as room_encode
from noita_rl.cli.rooms import preview_cmd as room_preview
from noita_rl.cli.rooms import show as room_show
from noita_rl.cli.train_cmd import train
from noita_rl.cli.verify_cmd import verify
from noita_rl.debug.curve import curve_runs
from noita_rl.debug.inspect import inspect_run
from noita_rl.debug.why import why
from noita_rl.generator import make_room, render

app = App(name="noita-rl", help="Noita RL toolkit")
settings_app = App(name="settings", help="Toolkit paths and training defaults (NOITA_RL_*)")
mod_app = App(name="mod-settings", help="In-game mod_settings.bin")
room_app = App(name="room", help="Cave blueprints and the skills curriculum bank")

app.command(settings_app)
app.command(mod_app)
app.command(room_app)
app.command(level_app)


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


@room_app.command(help="Write a room script as course JSON.")
def encode(builtin: str, out: Path | None = None, seed: int = 0) -> int:
    if builtin not in ENCODE_NAMES:
        print(f"name must be one of: {', '.join(ENCODE_NAMES)}")
        return 1
    return room_encode(builtin, out=out, seed=seed)


@room_app.command(help="PNG previews of generated caves under output/catalog/.")
def preview(
    curriculum: str = "skills",
    out: Path | None = None,
    seeds: int = 4,
    difficulties: int = 4,
) -> int:
    return room_preview(curriculum=curriculum, out=out, seeds=seeds, difficulties=difficulties)


@room_app.command(help="Write a large challenging cave bank under output/catalog/bank/.")
def bank(out: Path | None = None, seeds: int = 32) -> int:
    return room_bank(out=out, seeds=seeds)


@room_app.command(name="show", help="Summarize an NRE blueprint string.")
def room_show_cmd(blueprint: str) -> int:
    return room_show(blueprint)


@room_app.command(help="Print a generated movement room.")
def movement(difficulty: float = 0.3, seed: int = 0, count: int = 1) -> int:
    rooms = [make_room("movement", difficulty, seed + i) for i in range(max(1, count))]
    for room in rooms:
        print(room.name)
        print("\n".join(render(room)))
        print()
    return 0


@app.command(help="Break down episode success by skill, difficulty, and generated-room features.")
def debug_why(run: Path, last: int = 500) -> int:
    return why(run, last)


@app.command(help="Summarize a training run's recent episodes.")
def debug_inspect(run: Path, last: int = 200) -> int:
    return inspect_run(run, last)


@app.command(help="Print benchmark scores vs training steps.")
def debug_curve(*runs: Path) -> int:
    return curve_runs(list(runs))


app.command(train)
app.command(evaluate)
app.command(play)
app.command(compare)
app.command(benchmark)
app.command(dump_obs)
app.command(dump_obs_all)
app.command(record)
app.command(replay)
app.command(map_world, name="map")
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
