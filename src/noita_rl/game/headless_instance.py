import contextlib
import ctypes
import os

try:
    import fcntl
except ImportError:
    fcntl = None
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from noita_rl.game.modsettings import Value

from noita_rl.game.exe_patch import PATCHES, patch_exe
from noita_rl.game.provision import provision

MOD_SOURCE = Path(__file__).resolve().parents[3] / "game" / "mod"
SKIP = {"mods", "save00", "save_shared", "logger.txt", "crashes"}
GAMEMODE_INDEX = 4


class NoitaInstance:
    def __init__(  # noqa: PLR0913
        self,
        game_dir: Path,
        workdir: Path,
        rooms: "Sequence[str]",
        *,
        width: int = 1280,
        height: int = 720,
        internal_size: tuple[int, int] | None = None,
        render_threads: int = 2,
        overlay: bool = False,
        world: str = "skills",
        mod_source: Path = MOD_SOURCE,
        prefix_template: Path | None = None,
        gpu: str = "",
        fast: bool = False,
        contextual_rewards: bool = False,
        forest_progress_reward: bool = False,
        exit_only_reward: bool = False,
        counterattack_bonus: bool = False,
        combat_stall_penalty: bool = False,
        aimed_shot_bonus: bool = False,
        projectile_damage_bonus: bool = False,
        fixed_wand_spells: bool = False,
        log: "Callable[[str], None]" = print,
    ) -> None:
        self.game_dir = Path(game_dir)
        self.workdir = Path(workdir)
        self.rooms = list(rooms)
        self.width, self.height, self.internal_size = width, height, internal_size
        self.render_threads = render_threads
        self.overlay = overlay
        self.world = world
        self.world_seed: int | None = None
        self.world_frames: int | None = None
        self.gpu = gpu
        self.fast = fast
        self.contextual_rewards = contextual_rewards
        self.forest_progress_reward = forest_progress_reward
        self.exit_only_reward = exit_only_reward
        self.counterattack_bonus = counterattack_bonus
        self.combat_stall_penalty = combat_stall_penalty
        self.aimed_shot_bonus = aimed_shot_bonus
        self.projectile_damage_bonus = projectile_damage_bonus
        self.fixed_wand_spells = fixed_wand_spells
        self.mod_source = Path(mod_source)
        self.shared = self.workdir.parent / "noita_rl_shared"
        self.prefix_template = Path(prefix_template or self.shared / "wine_prefix_template")
        self.log = log
        self.game = self.workdir / "game"
        self.prefix = self.workdir / "prefix"
        self.display: int | None = None
        self._xvfb: subprocess.Popen | None = None
        self._wine: subprocess.Popen | None = None

    @property
    def channel_dir(self) -> Path:
        return self.game

    def _wine_env(self) -> dict[str, str]:
        env = dict(os.environ)
        env.update(
            WINEPREFIX=str(self.prefix),
            WINEARCH="win32",
            WINEDEBUG="-all",
            WINEDLLOVERRIDES="mscoree,mshtml=",
            DISPLAY=f":{self.display}",
        )
        if self.gpu:
            env.pop("LIBGL_ALWAYS_SOFTWARE", None)
            env.pop("GALLIUM_DRIVER", None)
        else:
            env.update(
                LIBGL_ALWAYS_SOFTWARE="1",
                GALLIUM_DRIVER="llvmpipe",
                LP_NUM_THREADS=str(self.render_threads),
            )
        return env

    def _ensure_prefix(self) -> None:
        if (self.prefix / "system.reg").exists():
            return
        template = self.prefix_template
        template.parent.mkdir(parents=True, exist_ok=True)
        lock_path = template.parent / f"{template.name}.lock"
        with lock_path.open("w") as lock:
            if fcntl is not None:
                fcntl.flock(lock, fcntl.LOCK_EX)
            if not (template / "system.reg").exists():
                self.log(f"Creating Wine prefix template {template}")
                env = self._wine_env()
                env["WINEPREFIX"] = str(template)
                wineboot = shutil.which("wineboot") or "wineboot"
                subprocess.run(
                    [wineboot, "--init"],
                    env=env,
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=300,
                )
                wineserver = shutil.which("wineserver") or "wineserver"
                subprocess.run(
                    [wineserver, "-w"],
                    env=env,
                    check=True,
                    timeout=120,
                )
        shutil.rmtree(self.prefix, ignore_errors=True)
        shutil.copytree(template, self.prefix, symlinks=True)

    def _build_game_dir(self) -> None:
        shutil.rmtree(self.game, ignore_errors=True)
        (self.game / "mods").mkdir(parents=True)
        (self.game / "crashes").mkdir()
        for entry in self.game_dir.iterdir():
            if entry.name not in SKIP:
                (self.game / entry.name).symlink_to(entry)
        if self.fast:
            exe = self.game / "noita.exe"
            exe.unlink()
            exe.write_bytes(patch_exe((self.game_dir / "noita.exe").read_bytes(), PATCHES))
        mod = self.game / "mods" / "noita_rl"
        shutil.copytree(self.mod_source, mod)
        xml = (mod / "mod.xml").read_text(encoding="utf-8")
        unrestricted = xml.replace(
            'request_no_api_restrictions="0"', 'request_no_api_restrictions="1"'
        )
        if 'request_no_api_restrictions="1"' not in unrestricted:
            msg = f"Can't enable the file channel: no request_no_api_restrictions in {mod}"
            raise RuntimeError(msg)
        (mod / "mod.xml").write_text(unrestricted, encoding="utf-8")
        extra: dict[str, Value] = {
            "noita_rl.channel": ".",
            "noita_rl.world": self.world,
            "noita_rl.contextual_rewards": self.contextual_rewards,
            "noita_rl.forest_progress_reward": self.forest_progress_reward,
            "noita_rl.exit_only_reward": self.exit_only_reward,
            "noita_rl.counterattack_bonus": self.counterattack_bonus,
            "noita_rl.combat_stall_penalty": self.combat_stall_penalty,
            "noita_rl.aimed_shot_bonus": self.aimed_shot_bonus,
            "noita_rl.projectile_damage_bonus": self.projectile_damage_bonus,
            "noita_rl.fixed_wand_spells": self.fixed_wand_spells,
        }
        if self.world_seed is not None:
            extra["noita_rl.world_seed"] = float(self.world_seed)
        if self.world_frames is not None:
            extra["noita_rl.world_frames"] = float(self.world_frames)
        provision(
            self.game,
            self.rooms,
            overlay=self.overlay,
            width=self.width,
            height=self.height,
            internal_size=self.internal_size,
            sandbox=False,
            extra=extra,
        )

    def _start_xvfb(self) -> None:
        read, write = os.pipe()
        xvfb = shutil.which("Xvfb") or "Xvfb"
        log_path = self.workdir / "xvfb.log"
        with log_path.open("wb") as log_file:
            self._xvfb = subprocess.Popen(
                [
                    xvfb,
                    "-displayfd",
                    str(write),
                    "-screen",
                    "0",
                    f"{self.width}x{self.height}x24",
                    "-nolisten",
                    "tcp",
                ],
                pass_fds=(write,),
                stdout=subprocess.DEVNULL,
                stderr=log_file,
                start_new_session=True,
                preexec_fn=_die_with_parent,
            )
        os.close(write)
        with os.fdopen(read) as pipe:
            number = pipe.readline().strip()
        if not number:
            msg = f"Xvfb did not start; see {self.workdir / 'xvfb.log'}"
            raise RuntimeError(msg)
        self.display = int(number)

    def start(self) -> None:
        self.close()
        self.workdir.mkdir(parents=True, exist_ok=True)
        self._start_xvfb()
        self._ensure_prefix()
        self._build_game_dir()
        for stale in ("noita_rl_obs.bin", "noita_rl_act.txt"):
            (self.game / stale).unlink(missing_ok=True)
        wine = shutil.which("wine") or "wine"
        command: list[str] = []
        if self.gpu:
            vglrun = shutil.which("vglrun")
            if vglrun:
                command += [vglrun, "-d", self.gpu]
        command += [
            wine,
            "explorer",
            f"/desktop=noita,{self.width}x{self.height}",
            "noita.exe",
            "-no_logo_splashes",
            "-always_store_userdata_in_workdir",
            "-gamemode",
            str(GAMEMODE_INDEX),
        ]
        noita_log = self.workdir / "noita.log"
        with noita_log.open("wb") as log_file:
            self._wine = subprocess.Popen(
                command,
                cwd=self.game,
                env=self._wine_env(),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                preexec_fn=_die_with_parent,
            )
        renderer = f"GPU {self.gpu}" if self.gpu else "software OpenGL"
        self.log(f"Started Noita on display :{self.display} in {self.workdir} ({renderer})")

    def running(self) -> bool:
        return self._wine is not None and self._wine.poll() is None

    def close(self) -> None:
        if self._wine is not None:
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                wineserver = shutil.which("wineserver") or "wineserver"
                subprocess.run(
                    [wineserver, "-k"],
                    env=self._wine_env(),
                    timeout=20,
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            _kill_group(self._wine)
            self._wine = None
        if self._xvfb is not None:
            _kill_group(self._xvfb)
            self._xvfb = None
        self.display = None

    def restart(self) -> None:
        self.log(f"Restarting Noita in {self.workdir}")
        self.start()


def _die_with_parent() -> None:
    ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGKILL)


def _kill_group(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + 5
    while process.poll() is None and time.monotonic() < deadline:
        time.sleep(0.05)
    if process.poll() is None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
