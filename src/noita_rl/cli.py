from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from noita_rl.settings import Settings


def cmd_install_mod(args: argparse.Namespace) -> int:
    settings = Settings()
    source = Path(args.source) if args.source else settings.mod_source
    dest = Path(args.dest) if args.dest else settings.mod_install
    if not getattr(args, "force", False) and noita_is_running():
        print("Noita is running. Close it first: Noita only loads mod files at startup, and")
        print("replacing them while it runs can leave the old version active. (--force skips this check.)")
        return 1
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest)
    print(f"Installed {source} -> {dest}")
    return 0


def stale_mod_files(source: Path, dest: Path) -> list[str]:
    """Files in the repo's mod folder that are missing or different in the installed copy."""
    import filecmp

    filecmp.clear_cache()  # its cache keys on size and mtime, which a copy can leave equal
    stale = []
    for path in sorted(source.rglob("*")):
        if path.is_file():
            relative = path.relative_to(source)
            installed = dest / relative
            if not installed.is_file() or not filecmp.cmp(path, installed, shallow=False):
                stale.append(relative.as_posix())
    return stale


def noita_is_running() -> bool:
    """True if a noita.exe process exists (Windows only; False elsewhere or on error)."""
    import subprocess

    if sys.platform != "win32":
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq noita.exe", "/NH"],
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "noita.exe" in out.lower()


def cmd_smoke_test(args: argparse.Namespace) -> int:
    from noita_rl.env import NoitaRLEnv

    env = NoitaRLEnv(room=getattr(args, "room", 1))
    try:
        obs, info = env.reset()
        print(f"reset frame={info['frame']} room={info['room']} sensors={obs.shape}")
        obs, reward, terminated, truncated, info = env.step(0)
        print(f"step reward={reward} frame={info['frame']} terminated={terminated} truncated={truncated}")
        return 0
    finally:
        env.close()


def cmd_debug_status(args: argparse.Namespace) -> int:
    from noita_rl.modsettings import default_mod_settings_path, read_mod_settings

    path = Path(args.settings) if args.settings else default_mod_settings_path()
    try:
        settings = read_mod_settings(path)
    except (OSError, ValueError) as error:
        print(f"Could not read {path}: {error}")
        return 1
    print(f"{path}")
    for name, value in sorted(settings.items()):
        if not name.startswith("noita_rl."):
            continue
        shown = value if not isinstance(value, str) or len(value) <= 120 else f"<{len(value)} chars>"
        print(f"  {name} = {shown}")
    stage = settings.get("noita_rl.debug_stage")
    if stage is None:
        print("No editor breadcrumbs yet: the mod has not run since it was installed.")
    else:
        print(f"Last stage reached: {stage}")
    return 0


def cmd_export_course(args: argparse.Namespace) -> int:
    """Write a saved course's rooms to JSON, for training on machines without your saves."""
    import json

    from noita_rl.modsettings import default_mod_settings_path, read_mod_settings
    from noita_rl.room_sync import course_blueprints, course_room_ids

    path = Path(args.settings) if args.settings else default_mod_settings_path()
    settings = read_mod_settings(path)
    ids = course_room_ids(settings, args.slot)
    if not ids:
        print(f"Course slot {args.slot} is empty in {path}")
        return 1
    try:
        rooms = course_blueprints(settings, ids)
    except ValueError as error:
        print(error)
        return 1
    text = json.dumps({"rooms": rooms}, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"Wrote {len(rooms)} rooms ({', '.join(ids)}) to {args.out}")
    else:
        print(text, end="")
    return 0


def cmd_sync_rooms(args: argparse.Namespace) -> int:
    import struct
    import time

    from noita_rl.modsettings import default_mod_settings_path, read_mod_settings
    from noita_rl.room_sync import SYNC_REQUEST_KEY, sync_courses, sync_rooms

    source = Path(args.settings) if args.settings else default_mod_settings_path()
    output = Path(args.out)
    course_output = Path(args.courses_out) if args.courses_out else output.parent / "courses"
    previous_error = None
    last_request = None
    continuous = args.watch or args.on_request
    if continuous:
        event = "in-game sync requests" if args.on_request else "room saves"
        print(f"Watching {source} for {event}. Press Ctrl+C to stop.", flush=True)
    try:
        while True:
            try:
                settings = read_mod_settings(source)
                request = settings.get(SYNC_REQUEST_KEY)
                if not args.on_request or (request is not None and request != last_request):
                    for path in sync_rooms(settings, output):
                        print(f"Saved {path}", flush=True)
                    for path in sync_courses(settings, course_output):
                        print(f"Saved {path}", flush=True)
                    if args.on_request:
                        print(f"Synced rooms to {output} and courses to {course_output}", flush=True)
                    last_request = request
            except (OSError, ValueError, IndexError, struct.error) as error:
                message = f"Could not sync all rooms and courses from {source}: {error}"
                if message != previous_error:
                    print(message, file=sys.stderr, flush=True)
                previous_error = message
                if not continuous:
                    return 1
            else:
                previous_error = None
                if not continuous:
                    return 0
            time.sleep(1)
    except KeyboardInterrupt:
        return 0


def cmd_games(args: argparse.Namespace) -> int:
    from noita_rl.training.games import join_pool

    host, port = args.connect.rsplit(":", 1)
    return join_pool(host, int(port), args.count)


def cmd_headless(args: argparse.Namespace) -> int:
    """Linux: launch one headless Noita and keep it running with idle actions (debugging)."""
    import time

    from noita_rl.envs import course_rooms
    from noita_rl.platform.linux.instance import NoitaInstance

    instance = NoitaInstance(Path(args.game_dir), Path(args.workdir), course_rooms(args.course),
                             overlay=True, render_threads=args.render_threads)
    from noita_rl.channel import FileChannel
    from noita_rl.cli import describe_agent_packet

    instance.start()
    print(f"Running on DISPLAY=:{instance.display}; channel files in {instance.channel_dir}. Ctrl+C stops.")
    try:
        # The game waits for a controller at every decision frame: be one that does nothing.
        channel = FileChannel(instance.channel_dir)
        packet = channel.sync(180)
        print(describe_agent_packet(packet), flush=True)
        last = time.monotonic()
        while instance.running():
            packet = channel.act(0, repeat=4)
            if packet.terminal:
                packet = channel.act(0, command=0)  # restart the room
            if time.monotonic() - last > 10:
                print(describe_agent_packet(packet), flush=True)
                last = time.monotonic()
        print("Noita exited.")
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        instance.close()


def describe_agent_packet(packet) -> str:
    done = f"  DONE ({packet.reason.name.lower()})" if packet.terminal else ""
    goal = f"{packet.goal_dist:.0f} px ({packet.goal_dx:+.0f},{packet.goal_dy:+.0f})" if packet.has_goal else "none"
    rays = " ".join(f"{d:.0f}" for d in packet.rays)
    return "\n".join([
        f"frame {packet.frame}  episode {packet.episode}  room {packet.room_index}/{packet.room_count}"
        f"  attempt {packet.attempt}  {packet.objective.name.lower()}  cmd {packet.cmd_seq}{done}",
        f"  time {packet.steps}/{packet.max_steps} steps  reward {packet.reward:+.3f}"
        f"  return {packet.episode_return:+.3f}",
        f"  pos {packet.x:.1f},{packet.y:.1f}  vel {packet.vx:.1f},{packet.vy:.1f}"
        f"  {'ground' if packet.on_ground else 'air'}  hp {packet.hp:.2f}/{packet.max_hp:.2f}"
        f"  gold {packet.gold}  mana {packet.mana}/{packet.mana_max}",
        f"  goal {goal}{' IN' if packet.in_goal else ''}  enemies {packet.enemies_alive}"
        f"  gold left {packet.gold_left}  keys {'+'.join(sorted(packet.buttons)) or 'none'}"
        f"  aim {packet.aim_x:+.2f},{packet.aim_y:+.2f}",
        f"  rays {rays}",
    ])


def cmd_agent_probe(args: argparse.Namespace) -> int:
    """Read the RL-agent telemetry strip from Noita's window, and optionally send input.

    By default this works with Noita in the background: the window's own contents are
    captured (PrintWindow) and keys are posted to Noita's window only. Noita must not be
    minimized, and must not pause when unfocused (see `noita-rl configure-noita`).
    --focus uses the old method instead: bring Noita to the front and copy the screen.
    """
    import time

    import win32gui

    from noita_rl.platform.windows.capture import MssFrameCapture, PrintWindowCapture
    from noita_rl.platform.windows.input import NoitaWindowInput
    from noita_rl.platform.windows.process import (
        WindowsProcessController,
        client_area,
        focus_window,
        make_dpi_aware,
    )
    from noita_rl.telemetry.agent_packet import BUTTONS, decode_agent_strip

    hold = {name.strip() for name in args.hold.split(",") if name.strip()} if args.hold else set()
    if hold - set(BUTTONS):
        print(f"Unknown keys {sorted(hold - set(BUTTONS))}. Choose from: {', '.join(BUTTONS)}")
        return 2
    make_dpi_aware()
    settings = Settings()
    window = WindowsProcessController(str(settings.noita_exe), []).find_window(settings.window_title)
    if window is None:
        print("No Noita window found (noita.exe). Start Noita with Mode = RL agent.")
        return 1
    if win32gui.IsIconic(window.hwnd) and not args.focus:
        print("Noita is minimized, so it draws nothing to read. Restore it (it can stay behind other")
        print("windows), and run `noita-rl configure-noita` once so it keeps running unfocused.")
        return 1
    terminal = win32gui.GetForegroundWindow()
    if args.focus:
        focus_window(window.hwnd)
    keys = NoitaWindowInput(window.hwnd)
    capture = MssFrameCapture() if args.focus else PrintWindowCapture()
    try:
        return _probe(args, settings, window.hwnd, client_area, capture, keys, hold, decode_agent_strip, time)
    finally:
        keys.release_all()
        if args.focus and terminal and terminal != window.hwnd and not args.stay:
            try:
                focus_window(terminal, settle_s=0)
            except Exception:  # noqa: BLE001 - focus is a convenience
                pass


def _probe(args, settings, hwnd, client_area, capture, keys, hold, decode, time) -> int:
    if args.room is not None or args.restart:
        keys.send_agent_command(args.room)
        time.sleep(0.2)
    hint = None
    deadline = time.time() + args.seconds
    last_frame = -1
    first = None
    while True:
        keys.hold(hold)
        window = client_area(hwnd)  # re-read: the window may have been restored or moved
        try:
            pixels = capture.capture(window)
            packet, hint = decode(pixels, hint)
        except ValueError as error:
            print(f"Could not read the strip: {error}")
            print(f"  (captured Noita's {window.width}x{window.height} area)")
            stale = stale_mod_files(settings.mod_source, settings.mod_install)
            if stale:
                print(f"The installed mod is out of date ({len(stale)} files differ, e.g. {stale[0]}).")
                print("Close Noita, run `uv run noita-rl install-mod`, then start a new game.")
            if args.save and "pixels" in locals():
                from PIL import Image

                Image.fromarray(pixels).save(args.save)
                print(f"Saved the screenshot to {args.save}")
            return 1
        first = first or (packet, time.time())
        if packet.frame != last_frame:
            last_frame = packet.frame
            print(describe_agent_packet(packet))
            print(f"  (strip at {hint[0]:.1f},{hint[1]:.1f}, {hint[2]:.2f} px per cell)")
        if time.time() >= deadline:
            break
        time.sleep(0.25 if hold else 0.5)
    start, started = first
    elapsed = time.time() - started
    if elapsed >= 1:
        frames = packet.frame - start.frame
        print(f"Noita ran {frames} frames in {elapsed:.1f} s ({frames / elapsed:.0f} per second)."
              + ("  It looks paused: run `noita-rl configure-noita`." if frames == 0 else ""))
    if hold:
        seen = set(packet.buttons)
        print(f"Mod saw keys: {', '.join(sorted(seen)) or 'none'} (sent: {', '.join(sorted(hold))})")
        if not hold <= seen:
            print("Some keys did not reach the mod. Noita may not accept keys while in the background.")
            return 1
    return 0


def cmd_configure_noita(args: argparse.Namespace) -> int:
    """Make Noita keep running in the background: windowed, no pause when unfocused."""
    from noita_rl.noita_config import BACKGROUND_SETTINGS, configure, default_config_path

    path = Path(args.config) if args.config else default_config_path()
    if noita_is_running():
        print("Close Noita first: it rewrites config.xml when it exits, which would undo this.")
        return 1
    backup = path.with_name(path.name + ".noita_rl_backup")
    if args.undo:
        if not backup.exists():
            print(f"No backup at {backup}; nothing to undo.")
            return 1
        shutil.copy2(backup, path)
        print(f"Restored {path} from {backup}")
        return 0
    try:
        before, made = configure(path)
    except (OSError, ValueError) as error:
        print(f"Could not update {path}: {error}")
        return 1
    for name, value in BACKGROUND_SETTINGS.items():
        print(f"  {name}: {before[name]} -> {value}")
    print(f"Updated {path}" + (f" (original saved as {made.name})" if made else " (already set)"))
    print("Noita now runs windowed and keeps going when you switch to other apps. Don't minimize it.")
    return 0


def cmd_mlflow_import(args: argparse.Namespace) -> int:
    from noita_rl.training.tracking import import_run

    failed = 0
    for folder in args.runs:
        result = import_run(folder, args.user)
        print(f"{folder}: {result or 'FAILED'}")
        failed += result is None
    return 1 if failed else 0


def cmd_agents(args: argparse.Namespace) -> int:
    from noita_rl.agents import agent_class, available_agents
    from noita_rl.envs import available_envs

    for name in available_agents():
        cls = agent_class(name)
        summary = (cls.__doc__ or "").strip().splitlines()[0] if cls.__doc__ else ""
        print(f"{name:<10} {summary}")
        for key, value in cls.defaults.items():
            print(f"{'':<12}{key} = {value!r}")
    print()
    print(f"Environments: {', '.join(available_envs())}")
    print("Set parameters with --set agent_params.<name>=<value>, or in a config file (configs/).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="noita-rl")
    sub = parser.add_subparsers(dest="command", required=True)

    install = sub.add_parser("install-mod", help="Copy the mod folder into the local Noita mods directory")
    install.add_argument("--source")
    install.add_argument("--dest")
    install.add_argument("--force", action="store_true", help="Install even if Noita is running")
    install.set_defaults(func=cmd_install_mod)

    debug = sub.add_parser("debug-status", help="Show the mod's saved settings and crash breadcrumbs")
    debug.add_argument("--settings", help="Path to mod_settings.bin (default: save00 in LocalLow)")
    debug.set_defaults(func=cmd_debug_status)

    probe = sub.add_parser("agent-probe", help="Read the RL-agent telemetry strip from the Noita window")
    probe.add_argument("--seconds", type=float, default=0, help="Keep reading for this long")
    probe.add_argument("--room", type=int, help="First send a command: start an episode in course room N")
    probe.add_argument("--restart", action="store_true", help="First send a command: restart the current room")
    probe.add_argument("--save", help="Save the screenshot here if the strip can't be read")
    probe.add_argument("--hold", help="Hold action keys while reading, e.g. right,jump")
    probe.add_argument("--focus", action="store_true",
                       help="Bring Noita to the front and copy the screen (old method)")
    probe.add_argument("--stay", action="store_true", help="With --focus: leave Noita in front afterwards")
    probe.set_defaults(func=cmd_agent_probe)

    configure = sub.add_parser("configure-noita",
                               help="Let Noita run in the background: windowed, no pause when unfocused")
    configure.add_argument("--config", help="Path to Noita's config.xml (default: save_shared in LocalLow)")
    configure.add_argument("--undo", action="store_true", help="Restore the backup made the first time")
    configure.set_defaults(func=cmd_configure_noita)

    smoke = sub.add_parser("smoke-test", help="Reset and step a running RL-agent course")
    smoke.add_argument("--room", type=int, default=1, help="1-based course room (default: 1)")
    smoke.set_defaults(func=cmd_smoke_test)

    from noita_rl.train import add_arguments

    train = sub.add_parser("train", help="Train any agent (ppo, dqn, reinforce, ...) on the game or the toy env")
    add_arguments(train)

    from noita_rl.evaluate import add_arguments as add_evaluate_arguments

    evaluate = sub.add_parser("evaluate", help="Watch and score a saved agent without training")
    add_evaluate_arguments(evaluate)

    from noita_rl.compare import add_arguments as add_compare_arguments

    compare = sub.add_parser("compare", help="Compare training runs side by side")
    add_compare_arguments(compare)

    export = sub.add_parser("export-course", help="Write a saved course's rooms to JSON (for headless training)")
    export.add_argument("--slot", type=int, default=1, help="Course slot (default: 1)")
    export.add_argument("--out", help="Output file (default: print)")
    export.add_argument("--settings", help="Path to mod_settings.bin (default: save00 in LocalLow)")
    export.set_defaults(func=cmd_export_course)

    sync = sub.add_parser("sync-rooms", help="Copy editor rooms and saved courses into JSON files")
    sync.add_argument("--out", default="rooms", help="Output directory (default: ./rooms)")
    sync.add_argument("--courses-out", help="Course output directory (default: courses next to the room directory)")
    sync.add_argument("--settings", help="Path to mod_settings.bin (default: save00 in LocalLow)")
    sync_mode = sync.add_mutually_exclusive_group()
    sync_mode.add_argument("--watch", action="store_true", help="Keep syncing while Noita is open")
    sync_mode.add_argument("--on-request", action="store_true", help="Wait for the in-game Sync rooms to repo button")
    sync.set_defaults(func=cmd_sync_rooms)

    headless = sub.add_parser("headless", help="Linux: run one headless Noita instance (debugging)")
    headless.add_argument("--game-dir", required=True, help="Noita install directory")
    headless.add_argument("--workdir", required=True, help="Scratch directory for this instance")
    headless.add_argument("--course", default="flat,step",
                          help="Course JSON from export-course, or built-in rooms (default: flat,step)")
    headless.add_argument("--render-threads", type=int, default=2)
    headless.set_defaults(func=cmd_headless)

    games = sub.add_parser("games", help="Add this machine's games to a `train --async-games` run elsewhere")
    games.add_argument("--connect", required=True, metavar="HOST:PORT", help="The trainer (its --port)")
    games.add_argument("--count", type=int, required=True, help="How many games to start here")
    games.set_defaults(func=cmd_games)

    track = sub.add_parser("mlflow-import", help="Copy finished run folders into MLflow (MLFLOW_TRACKING_URI)")
    track.add_argument("runs", type=Path, nargs="+", help="Run folders with a config.json")
    track.add_argument("--user", default="", help="Whose runs these are (default: you)")
    track.set_defaults(func=cmd_mlflow_import)

    agents = sub.add_parser("agents", help="List the available agents and their parameters")
    agents.set_defaults(func=cmd_agents)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
