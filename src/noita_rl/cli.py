from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from noita_rl.settings import Settings


def courses_dir(source: Path) -> Path:
    """The repository's shared courses: courses/ next to the mod folder."""
    return Path(source).resolve().parent / "courses"


def bundled_courses(source: Path) -> str:
    """files/shared_courses.lua as install-mod writes it (raises ValueError on a bad course)."""
    from noita_rl.courses import load_courses, render_lua

    return render_lua(load_courses(courses_dir(source)))


def export_local_courses(settings_path: Path | None, directory: Path, overwrite: bool = False,
                         only: str | None = None) -> int:
    """Copy courses saved in Noita into the repository. Returns the number of errors."""
    from noita_rl.courses import sync_local_courses
    from noita_rl.modsettings import default_mod_settings_path, read_mod_settings

    path = settings_path or default_mod_settings_path()
    if not path.exists():
        return 0  # Noita hasn't saved any mod settings on this machine yet
    try:
        settings = read_mod_settings(path)
    except (OSError, ValueError) as error:
        print(f"Couldn't read your saved courses ({error}); continuing without them.")
        return 1
    report = sync_local_courses(settings, directory, overwrite, only)
    labels = {"added": "Added to courses/", "updated": "Updated in courses/", "skipped": "Skipped",
              "error": "Error", "same": None, "old_slot": None}
    for status, message in report:
        if labels[status]:
            print(f"  {labels[status]}: {message}")
    old = [m for s, m in report if s == "old_slot"]
    if old:
        print(f"  Old unnamed course slots (no longer used): {'; '.join(old)}. Load one in the editor and "
              "Save course with a name to keep it; `noita-rl courses remove-old-slots` deletes them.")
    added = [m for s, m in report if s in ("added", "updated")]
    if added:
        print(f"Saved {len(added)} course(s) to {directory}. Commit them to share with the team.")
    return sum(status == "error" for status, _ in report)


def cmd_install_mod(args: argparse.Namespace) -> int:
    from noita_rl.courses import SHARED_LUA

    settings = Settings()
    source = Path(args.source) if args.source else settings.mod_source
    dest = Path(args.dest) if args.dest else settings.mod_install
    if not getattr(args, "force", False) and noita_is_running():
        print("Noita is running. Close it first: Noita only loads mod files at startup, and")
        print("replacing them while it runs can leave the old version active. (--force skips this check.)")
        return 1
    if not getattr(args, "no_export", False):
        export_local_courses(Path(args.settings) if getattr(args, "settings", None) else None,
                             courses_dir(source))
    try:
        shared = bundled_courses(source)
    except (OSError, ValueError, KeyError) as error:
        print(f"Not installed: a shared course is invalid: {error}")
        return 1
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest)
    (dest / SHARED_LUA).write_bytes(shared.encode("utf-8"))  # exact bytes: no CRLF translation
    count = shared.count("{name = ")
    print(f"Installed {source} -> {dest} ({count} shared course{'s' if count != 1 else ''})")
    return 0


def stale_mod_files(source: Path, dest: Path) -> list[str]:
    """Files in the repo's mod folder that are missing or different in the installed copy."""
    from noita_rl.courses import SHARED_LUA

    stale = []
    for path in sorted(source.rglob("*")):
        if path.is_file():
            relative = path.relative_to(source)
            installed = dest / relative
            if relative == SHARED_LUA:  # generated at install time from courses/
                try:
                    expected = bundled_courses(source).encode("utf-8")
                except (OSError, ValueError, KeyError):
                    expected = None
                if not installed.is_file() or installed.read_bytes() != expected:
                    stale.append(relative.as_posix())
                continue
            # Compare contents directly: filecmp caches by (size, mtime), which can return a
            # stale answer when a same-sized file is replaced within the same timestamp.
            if not installed.is_file() or installed.read_bytes() != path.read_bytes():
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


def cmd_courses_export(args: argparse.Namespace) -> int:
    """Copy courses saved in the editor into courses/ (install-mod does this too)."""
    directory = Path(args.dir) if args.dir else courses_dir(Settings().mod_source)
    settings = Path(args.settings) if args.settings else None
    return 1 if export_local_courses(settings, directory, args.overwrite, args.name) else 0


def cmd_courses_remove_old_slots(args: argparse.Namespace) -> int:
    """Delete the numbered course slots of earlier editor versions from Noita's settings."""
    from noita_rl.courses import is_old_slot_setting
    from noita_rl.modsettings import default_mod_settings_path, remove_mod_settings

    path = Path(args.settings) if args.settings else default_mod_settings_path()
    if noita_is_running():
        print("Close Noita first: it rewrites its settings file when it exits.")
        return 1
    if not path.exists():
        print(f"No Noita settings at {path}.")
        return 0
    try:
        removed = remove_mod_settings(path, is_old_slot_setting)
    except (OSError, ValueError) as error:
        print(f"Nothing changed: {error}")
        return 1
    if not removed:
        print("No old course slots to remove.")
        return 0
    print(f"Removed {len(removed)} old course slot setting(s): {', '.join(removed)}")
    print(f"The original file is saved as {path.name}.noita_rl_backup next to it.")
    return 0


def cmd_courses_list(args: argparse.Namespace) -> int:
    from noita_rl.courses import load_course, local_courses, local_saved_courses
    from noita_rl.modsettings import default_mod_settings_path, read_mod_settings

    directory = Path(args.dir) if args.dir else courses_dir(Settings().mod_source)
    print(f"Courses in {directory}:")
    files = sorted(directory.glob("*.json")) if directory.is_dir() else []
    for file in files:
        try:
            course = load_course(file)
            print(f"  {course['name']:<20} {len(course['rooms'])} rooms: {' > '.join(course['rooms'])}"
                  + (f"  ({course['description']})" if course["description"] else ""))
        except (OSError, ValueError, KeyError) as error:
            print(f"  {file.name:<20} INVALID: {error}")
    if not files:
        print("  none yet: save a course in the editor, then run `noita-rl install-mod`")
    path = Path(args.settings) if args.settings else default_mod_settings_path()
    try:
        local = read_mod_settings(path)
    except (OSError, ValueError):
        local = {}
    saved, old = local_saved_courses(local), local_courses(local)
    in_repo = {file.stem for file in files}
    print("Saved in Noita, waiting for `noita-rl install-mod`:")
    waiting = {name: rooms for name, rooms in saved.items()}
    for name, rooms in waiting.items():
        note = "  (a different version is in the repo)" if name in in_repo else ""
        print(f"  {name:<20} {len(rooms)} rooms: {' > '.join(rooms)}{note}")
    if not waiting:
        print("  none")
    if old:
        print(f"Old numbered course slots (no longer used): {', '.join(map(str, old))}. "
              "`noita-rl courses remove-old-slots` deletes them.")
    return 0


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
    install.add_argument("--no-export", action="store_true",
                         help="Don't copy your named saved courses to courses/ first")
    install.add_argument("--settings", help="Path to mod_settings.bin (default: save00 in LocalLow)")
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

    courses = sub.add_parser("courses", help="Share courses through the repository (courses/*.json)")
    courses_sub = courses.add_subparsers(dest="courses_command", required=True)
    export = courses_sub.add_parser("export", help="Copy courses saved in the editor into courses/ (install-mod does this too)")
    export.add_argument("--name", help="Only this saved course")
    export.add_argument("--overwrite", action="store_true", help="Replace a different existing course file")
    export.add_argument("--settings", help="Path to mod_settings.bin (default: save00 in LocalLow)")
    export.add_argument("--dir", help="Courses folder (default: courses/ in the repository)")
    export.set_defaults(func=cmd_courses_export)
    old_slots = courses_sub.add_parser("remove-old-slots",
                                       help="Delete numbered course slots left by earlier editor versions")
    old_slots.add_argument("--settings", help="Path to mod_settings.bin (default: save00 in LocalLow)")
    old_slots.set_defaults(func=cmd_courses_remove_old_slots)
    listing = courses_sub.add_parser("list", help="Show shared courses and your saved course slots")
    listing.add_argument("--settings", help="Path to mod_settings.bin (default: save00 in LocalLow)")
    listing.add_argument("--dir", help="Courses folder (default: courses/ in the repository)")
    listing.set_defaults(func=cmd_courses_list)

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

    agents = sub.add_parser("agents", help="List the available agents and their parameters")
    agents.set_defaults(func=cmd_agents)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
