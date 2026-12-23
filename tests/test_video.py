import numpy as np
import pytest

imageio = pytest.importorskip("imageio")


def test_episode_recorder_writes_mp4(tmp_path):
    from noita_rl.video import EpisodeRecorder

    rec = EpisodeRecorder(tmp_path, fps=10)
    rec.start_episode(1, {"room": 1, "reason": "success", "skill": "jump", "difficulty": 0.2})
    for i in range(6):
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        frame[:, :, 0] = i * 40
        rec.add_frame(frame)
    path = rec.close_episode()
    assert path is not None and path.is_file() and path.stat().st_size > 100