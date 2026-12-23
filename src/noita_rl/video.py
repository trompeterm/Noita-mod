"""Capture gameplay frames and write MP4 clips (evaluate and benchmark only)."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

OUTPUT_ROOT = Path("outputs")


def can_record(env) -> bool:
    unwrapped = env.unwrapped if hasattr(env, "unwrapped") else env
    name = unwrapped.__class__.__name__
    return name in ("NoitaRLEnv", "HeadlessNoitaEnv", "WorldNoitaEnv")


def capture_frame(env) -> np.ndarray | None:
    """RGB HxWx3 from the live window or headless X display, or None if unsupported."""
    unwrapped = env.unwrapped if hasattr(env, "unwrapped") else env
    if getattr(unwrapped, "_last_frame_rgb", None) is not None:
        return unwrapped._last_frame_rgb
    display = getattr(getattr(unwrapped, "instance", None), "display", None)
    if display is None:
        return None
    return grab_x_display(f":{display}")


def grab_x_display(display: str, width: int | None = None, height: int | None = None) -> np.ndarray:
    from Xlib import X
    from Xlib import display as xdisplay

    conn = xdisplay.Display(display)
    root = conn.screen().root
    geom = root.get_geometry()
    w = width or geom.width
    h = height or geom.height
    raw = root.get_image(0, 0, w, h, X.ZPixmap, 0xFFFFFFFF)
    return np.frombuffer(raw.data, np.uint8).reshape(h, w, 4)[:, :, 2::-1].copy()


def default_output_dir(kind: str, label: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe = re.sub(r"[^\w.-]+", "_", label)[:80]
    return OUTPUT_ROOT / kind / f"{safe}-{stamp}"


def episode_video_name(episode: int, info: dict[str, Any]) -> str:
    skill = info.get("skill") or ""
    diff = info.get("difficulty")
    diff_s = f"_d{float(diff):.2f}" if diff not in (None, "") else ""
    skill_s = f"_{skill}" if skill else ""
    room = info.get("room_name") or f"room{info.get('room', '?')}"
    reason = str(info.get("reason", "done"))
    room_s = re.sub(r"[^\w.-]+", "_", str(room))[:40]
    return f"ep{episode:03d}{skill_s}{diff_s}_{room_s}_{reason}.mp4"


class EpisodeRecorder:
    """One MP4 per episode; call add_frame each step and close_episode when done."""

    def __init__(self, video_dir: Path, *, fps: float = 15.0, stride: int = 1) -> None:
        try:
            import imageio  # noqa: F401
        except ImportError as error:
            raise ImportError("imageio is required for video recording: uv sync --extra training") from error
        self.video_dir = Path(video_dir)
        self.video_dir.mkdir(parents=True, exist_ok=True)
        self.fps = fps
        self.stride = max(1, int(stride))
        self._writer = None
        self._path: Path | None = None
        self._frame_i = 0
        self._paths: list[Path] = []

    def add_frame(self, frame: np.ndarray | None) -> None:
        if frame is None or self._writer is None:
            return
        self._frame_i += 1
        if (self._frame_i - 1) % self.stride != 0:
            return
        if frame.dtype != np.uint8:
            frame = np.clip(frame, 0, 255).astype(np.uint8)
        self._writer.append_data(frame)

    def start_episode(self, episode: int, info: dict[str, Any]) -> Path:
        self.close_episode()
        import imageio

        self._path = self.video_dir / episode_video_name(episode, info)
        self._writer = imageio.get_writer(self._path, fps=self.fps, codec="libx264", quality=7)
        self._frame_i = 0
        return self._path

    def close_episode(self) -> Path | None:
        path = self._path
        if self._writer is not None:
            self._writer.close()
            self._paths.append(path)
        self._writer = None
        self._path = None
        return path

    @property
    def paths(self) -> list[Path]:
        return list(self._paths)

