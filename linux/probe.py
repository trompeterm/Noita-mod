"""Decode the telemetry strip from an X display and report game FPS.

    PYTHONPATH=src python3 linux/probe.py :1 [seconds]
"""
import sys
import time

import numpy as np
from Xlib import X, display

from noita_rl.telemetry.agent_packet import decode_agent_strip

d = display.Display(sys.argv[1])
root = d.screen().root
seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 5.0


def grab(w=min(1280, root.get_geometry().width), h=80):
    raw = root.get_image(0, 0, w, h, X.ZPixmap, 0xFFFFFFFF)
    return np.frombuffer(raw.data, np.uint8).reshape(h, w, 4)[:, :, 2::-1]  # BGRX -> RGB


hint, first, last, reads, errors = None, None, None, 0, 0
t0 = time.monotonic()
while time.monotonic() - t0 < seconds:
    t = time.perf_counter()
    try:
        packet, hint = decode_agent_strip(grab(), hint)
    except ValueError as e:
        errors += 1
        err = e
        continue
    reads += 1
    first = first or (time.monotonic(), packet)
    last = (time.monotonic(), packet)
    grab_ms = (time.perf_counter() - t) * 1000
if not last:
    sys.exit(f"no packet decoded ({errors} errors): {err}")
(ta, a), (tb, b) = first, last
p = b
print(f"room {p.room_index}/{p.room_count} ep {p.episode} attempt {p.attempt} {p.objective.name} "
      f"steps {p.steps}/{p.max_steps} return {p.episode_return:+.3f} reason {p.reason.name}")
print(f"pos {p.x:.0f},{p.y:.0f} vel {p.vx:.0f},{p.vy:.0f} ground {p.on_ground} hp {p.hp}/{p.max_hp} "
      f"goal {p.goal_dist:.0f}px buttons {sorted(p.buttons)} cmd_seq {p.cmd_seq}")
print(f"game fps {(b.frame - a.frame) / max(tb - ta, 1e-9):.1f}  reads/s {reads / seconds:.0f}  "
      f"decode errors {errors}  last read {grab_ms:.1f} ms  hint {hint}")
