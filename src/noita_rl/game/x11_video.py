import contextlib
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Self


class X11Recorder:
    def __init__(
        self,
        display: int,
        width: int,
        height: int,
        path: Path,
        *,
        fps: int = 30,
    ) -> None:
        self.path = Path(path)
        self._input = f":{display}.0"
        self._size = f"{width}x{height}"
        self._fps = fps
        self._process: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        if self._process is not None:
            return
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            msg = "ffmpeg not found; install ffmpeg to record headless video"
            raise RuntimeError(msg)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        display_num = self._input.split(".")[0]
        env["DISPLAY"] = display_num
        command = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "x11grab",
            "-draw_mouse",
            "0",
            "-video_size",
            self._size,
            "-framerate",
            str(self._fps),
            "-i",
            self._input,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(self.path),
        ]
        try:
            self._process = subprocess.Popen(  # noqa: S603
                command,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
        except OSError as error:
            msg = f"ffmpeg failed to start: {error}"
            raise RuntimeError(msg) from error
        time.sleep(0.2)

    def stop(self) -> None:
        proc = self._process
        if proc is None:
            return
        self._process = None
        if proc.poll() is None and proc.stdin is not None:
            with contextlib.suppress(OSError):
                proc.stdin.write(b"q")
                proc.stdin.flush()
        deadline = time.monotonic() + 15
        while proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        if proc.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                proc.send_signal(signal.SIGINT)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        if not self.path.is_file() or self.path.stat().st_size == 0:
            stderr = b""
            if proc.stderr is not None:
                with contextlib.suppress(OSError):
                    stderr = proc.stderr.read()
            detail = stderr.decode(errors="replace").strip()
            msg = f"ffmpeg did not write {self.path}"
            if detail:
                msg = f"{msg}: {detail}"
            raise RuntimeError(msg)

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()
