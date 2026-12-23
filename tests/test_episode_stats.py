from noita_rl.envs.toy import ToyCourseEnv
from noita_rl.episode_stats import EpisodeStats


def test_episode_stats_accumulates_damage():
    stats = EpisodeStats()
    stats.begin(4.0, 0)
    stats.observe(3.0, 10, 4.0)
    stats.observe(1.5, 20, 3.0)
    info = stats.as_info(1.5)
    assert info["damage_taken"] == 2.5
    assert info["hp_start"] == 4.0
    assert info["gold"] == 20


def test_toy_terminal_info_includes_damage_fields():
    env = ToyCourseEnv(layouts=["flat"], time_limit_s=1)
    env.reset()
    terminated = truncated = False
    info = {}
    while not (terminated or truncated):
        _, _, terminated, truncated, info = env.step(0)
    assert "hp_start" in info
    assert "damage_taken" in info