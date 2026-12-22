"""HeadlessNoitaEnv against a fake game that speaks the mod's file-channel protocol."""
import threading
import time

import pytest
from lupa.lua51 import LuaRuntime

from noita_rl.channel import ACT_FILE, MAGIC, OBS_FILE, FileChannel, button_mask
from noita_rl.env import HeadlessNoitaEnv
from noita_rl.telemetry.agent_packet import BUTTONS, SENSOR_VECTOR_SIZE
from test_agent import AGENT, BIT

GOAL_X = 216


class FakeGame(threading.Thread):
    """Moves 2 px per frame while "right" is held; reaching GOAL_X ends the episode."""

    def __init__(self, directory, rooms=2):
        super().__init__(daemon=True)
        self.dir, self.rooms = directory, rooms
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(BIT)
        self.lua.execute(AGENT.read_text())
        self.frame, self.episode, self.cmd_seq, self.room, self.x = 100, 1, 0, 1, 28.0
        self.ret, self.terminal, self.seq = 0.0, False, 0
        self.frozen = threading.Event()  # set: stop answering (a crashed game)
        self.stop = threading.Event()
        self.start()

    def write(self):
        s = self.lua.eval("function(t) return t end")(self.lua.table_from({
            "frame": self.frame, "episode": self.episode, "cmd_seq": self.cmd_seq,
            "room_index": self.room, "room_count": self.rooms, "attempt": 1, "objective": 1,
            "terminal": self.terminal, "reason": 1 if self.terminal else 0, "steps": 0, "max_steps": 1800,
            "reward": 0, "episode_return": self.ret, "x": self.x, "y": 140, "vx": 0, "vy": 0, "hp": 4,
            "max_hp": 4, "gold": 0, "on_ground": True, "has_goal": True, "in_goal": self.terminal,
            "overlay": False, "mana": 0, "mana_max": 0, "goal_dx": GOAL_X - self.x, "goal_dy": 0,
            "goal_dist": GOAL_X - self.x, "enemies_alive": 0, "gold_left": 0,
            "enemies": self.lua.table(), "golds": self.lua.table(),
            "rays": self.lua.table(*[160] * 16), "liquid_rays": self.lua.table(*[160] * 16),
            "danger": self.lua.table(*[False] * 16), "arrow_x": 1, "arrow_y": 0,
            "fuel": 1, "air": 1, "wet": 0}))
        data = bytes(self.lua.globals().NoitaAgent.pack(s).values())
        (self.dir / OBS_FILE).write_bytes(MAGIC + self.seq.to_bytes(4, "little") + data)

    def run(self):
        self.write()
        while not self.stop.is_set():
            try:
                parts = (self.dir / ACT_FILE).read_text().split()
                seq, mask, command, repeat, _ = map(int, parts)
            except (OSError, ValueError):
                time.sleep(0.001)
                continue
            if seq <= self.seq or self.frozen.is_set():
                time.sleep(0.001)
                continue
            self.seq = seq
            if command >= 0:  # takes effect next frame, as in the mod
                self.frame += 1
                self.episode, self.cmd_seq, self.x, self.ret, self.terminal = (
                    self.episode + 1, self.cmd_seq + 1, 28.0, 0.0, False)
                self.room = command or self.room
                self.write()
                continue
            for _ in range(repeat):
                self.frame += 1
                if mask & (1 << BUTTONS.index("right")):
                    self.x += 2
                    self.ret += 0.02
                if self.x >= GOAL_X:
                    self.terminal, self.ret = True, self.ret + 5
                    break
            self.write()


class FakeInstance:
    def __init__(self, directory):
        self.channel_dir = self.workdir = directory
        self.game, self.starts = None, 0

    def start(self):
        self.close()
        for name in (OBS_FILE, ACT_FILE):
            (self.channel_dir / name).unlink(missing_ok=True)
        self.game = FakeGame(self.channel_dir)
        self.starts += 1

    restart = start

    def running(self):
        return self.game is not None and self.game.is_alive()

    def close(self):
        if self.game:
            self.game.stop.set()
            self.game.join()
            self.game = None


@pytest.fixture
def env(tmp_path):
    env = HeadlessNoitaEnv(game_dir=tmp_path, workdir=tmp_path, instance=FakeInstance(tmp_path),
                           step_timeout_s=0.5, launch_timeout_s=5)
    yield env
    env.close()


def test_lockstep_episode_reaches_goal_and_advances_rooms(env):
    obs, info = env.reset()
    assert obs.shape == (SENSOR_VECTOR_SIZE,) and info["room"] == 1 and env.realtime is False
    right = 2  # index into ACTIONS
    total, steps = 0.0, 0
    while True:
        obs, reward, terminated, truncated, info = env.step(right)
        total += reward
        steps += 1
        assert info["elapsed_frames"] in (1, 2, 3, 4)
        if terminated or truncated:
            break
    assert terminated and info["is_success"] and steps == 24  # 188 px at 8 px per step
    assert total == pytest.approx(188 * 0.01 + 5)
    _, info = env.reset()
    assert info["room"] == 2  # success advances the course


def test_a_crashed_game_is_restarted_and_the_episode_truncated(env):
    env.reset()
    env.step(2)
    env.instance.game.frozen.set()
    _, reward, terminated, truncated, info = env.step(2)
    assert (reward, terminated, truncated, info["reason"]) == (0.0, False, True, "crash")
    assert env.instance.starts == 2 and env.restarts == 1
    env.reset()
    assert not env.step(2)[3]


def test_channel_waits_for_its_own_observation(tmp_path):
    game = FakeGame(tmp_path)
    try:
        channel = FileChannel(tmp_path)
        assert channel.sync().frame == 100 and channel.seq == 0
        packet = channel.act(button_mask({"right"}), repeat=4)
        assert packet.frame == 104 and packet.x == pytest.approx(36)
        with pytest.raises(TimeoutError):
            game.frozen.set()
            channel.act(0, timeout_s=0.2)
    finally:
        game.stop.set()


def test_random_order_mixes_rooms_whatever_the_outcome(tmp_path):
    env = HeadlessNoitaEnv(game_dir=tmp_path, workdir=tmp_path, instance=FakeInstance(tmp_path),
                           step_timeout_s=0.5, launch_timeout_s=5, order="random")
    try:
        assert {env.reset()[1]["room"] for _ in range(12)} == {1, 2}
        assert env.reset(options={"room": 2})[1]["room"] == 2  # asking for a room still works
    finally:
        env.close()
    with pytest.raises(ValueError, match="Unknown order"):
        HeadlessNoitaEnv(game_dir=tmp_path, workdir=tmp_path, instance=FakeInstance(tmp_path), order="best")


def test_gpu_auto_spreads_envs_over_visible_gpus(monkeypatch):
    from noita_rl.envs import gpu_device

    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0,1,2,3")
    assert [gpu_device("auto", i) for i in range(6)] == ["egl0", "egl1", "egl2", "egl3", "egl0", "egl1"]
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "2")
    assert gpu_device("auto", 5) == "egl"
    assert gpu_device("", 3) == "" and gpu_device("egl1", 0) == "egl1"
