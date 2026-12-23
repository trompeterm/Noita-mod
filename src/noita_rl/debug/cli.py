from __future__ import annotations

import argparse
import sys
from pathlib import Path


def cmd_status(args: argparse.Namespace) -> int:
    from noita_rl.cli import cmd_debug_status

    return cmd_debug_status(args)


def cmd_probe(args: argparse.Namespace) -> int:
    if args.display:
        return _linux_probe(args)
    from noita_rl.cli import cmd_agent_probe

    probe_args = argparse.Namespace(
        seconds=args.seconds, room=args.room, restart=args.restart,
        save=args.save, hold=args.hold, focus=args.focus, stay=args.stay,
    )
    return cmd_agent_probe(probe_args)


def _linux_probe(args: argparse.Namespace) -> int:
    import time

    import numpy as np
    from Xlib import X, display

    from noita_rl.telemetry.agent_packet import decode_agent_strip
    from noita_rl.video import OUTPUT_ROOT

    conn = display.Display(args.display)
    root = conn.screen().root
    seconds = args.seconds or 5.0

    def grab(w=min(1280, root.get_geometry().width), h=80):
        raw = root.get_image(0, 0, w, h, X.ZPixmap, 0xFFFFFFFF)
        return np.frombuffer(raw.data, np.uint8).reshape(h, w, 4)[:, :, 2::-1]

    hint, first, last, reads, errors = None, None, None, 0, 0
    err = None
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        try:
            packet, hint = decode_agent_strip(grab(), hint)
        except ValueError as e:
            errors += 1
            err = e
            continue
        reads += 1
        first = first or (time.monotonic(), packet)
        last = (time.monotonic(), packet)
    if not last:
        print(f"no packet decoded ({errors} errors): {err}")
        return 1
    (ta, a), (tb, b) = first, last
    p = b
    print(f"room {p.room_index}/{p.room_count} ep {p.episode} attempt {p.attempt} {p.objective.name} "
          f"steps {p.steps}/{p.max_steps} return {p.episode_return:+.3f} reason {p.reason.name}")
    print(f"game fps {(b.frame - a.frame) / max(tb - ta, 1e-9):.1f}  reads/s {reads / seconds:.0f}  "
          f"decode errors {errors}")
    if args.save:
        out = Path(args.save)
    else:
        out = OUTPUT_ROOT / "debug" / "probe_strip.png"
        out.parent.mkdir(parents=True, exist_ok=True)
    from PIL import Image

    Image.fromarray(grab(1280, 200)).save(out)
    print(f"Saved {out}")
    return 0


def cmd_shot(args: argparse.Namespace) -> int:
    from noita_rl.video import OUTPUT_ROOT, grab_x_display

    out = Path(args.output) if args.output else OUTPUT_ROOT / "debug" / "shot.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.display:
        from PIL import Image

        Image.fromarray(grab_x_display(args.display)).save(out)
    elif sys.platform == "win32":
        from noita_rl.cli import cmd_agent_probe

        probe = argparse.Namespace(seconds=0, room=None, restart=False, save=str(out), hold=None,
                                   focus=False, stay=False)
        return cmd_agent_probe(probe)
    else:
        print("Give --display :N for a headless Xvfb display, or run on Windows against the live game.")
        return 1
    print(f"Saved {out}")
    return 0


def cmd_fps(args: argparse.Namespace) -> int:
    import importlib.util

    repo = Path(__file__).resolve().parents[3]
    spec = importlib.util.spec_from_file_location("noita_linux_fps", repo / "linux" / "fps.py")
    fps_module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(fps_module)
    argv = ["fps", "--games", str(args.games), "--seconds", str(args.seconds)]
    if args.gpu:
        argv += ["--gpu", args.gpu]
    old = sys.argv
    sys.argv = argv
    try:
        fps_module.main()
    finally:
        sys.argv = old
    return 0


def cmd_why(args: argparse.Namespace) -> int:
    from noita_rl.debug.why import run as why_run

    return why_run(args.run, args.last)


def cmd_curve(args: argparse.Namespace) -> int:
    from noita_rl.debug.curve import run_paths

    return run_paths(args.runs, plot=not args.no_plot)


def cmd_inspect(args: argparse.Namespace) -> int:
    from noita_rl.debug.inspect import run as inspect_run

    return inspect_run(args.run, args.last)


def add_arguments(debug: argparse.ArgumentParser) -> None:
    sub = debug.add_subparsers(dest="debug_command", required=True)

    status = sub.add_parser("status", help="Mod settings and crash breadcrumbs")
    status.add_argument("--settings", help="Path to mod_settings.bin")
    status.set_defaults(func=cmd_status)

    probe = sub.add_parser("probe", help="Read telemetry (live window or headless X display)")
    probe.add_argument("--display", help="X display for headless, e.g. :12")
    probe.add_argument("--seconds", type=float, default=5)
    probe.add_argument("--save", help="Save a screenshot (outputs/debug/ by default)")
    probe.add_argument("--room", type=int)
    probe.add_argument("--restart", action="store_true")
    probe.add_argument("--hold")
    probe.add_argument("--focus", action="store_true")
    probe.add_argument("--stay", action="store_true")
    probe.set_defaults(func=cmd_probe)

    shot = sub.add_parser("shot", help="Screenshot a display or the live Noita window")
    shot.add_argument("--display", help="X display, e.g. :12")
    shot.add_argument("--output", help="PNG path (default outputs/debug/shot.png)")
    shot.set_defaults(func=cmd_shot)

    fps = sub.add_parser("fps", help="Measure headless game throughput")
    fps.add_argument("--games", type=int, default=1)
    fps.add_argument("--seconds", type=float, default=60)
    fps.add_argument("--gpu", default="")
    fps.set_defaults(func=cmd_fps)

    why = sub.add_parser("why", help="Break down success by skill, difficulty and room features")
    why.add_argument("run", type=Path)
    why.add_argument("--last", type=int, default=500)
    why.set_defaults(func=cmd_why)

    curve = sub.add_parser("curve", help="Benchmark score vs training steps")
    curve.add_argument("runs", type=Path, nargs="+")
    curve.add_argument("--no-plot", action="store_true")
    curve.set_defaults(func=cmd_curve)

    inspect_p = sub.add_parser("inspect", help="Summarize recent episodes for a run")
    inspect_p.add_argument("run", type=Path)
    inspect_p.add_argument("--last", type=int, default=200)
    inspect_p.set_defaults(func=cmd_inspect)


def run(args: argparse.Namespace) -> int:
    return int(args.func(args))