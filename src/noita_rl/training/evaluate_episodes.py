from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import gymnasium as gym

    from noita_rl.agents.base import Agent


def run_episodes(
    env: "gym.Env",
    agent: "Agent",
    *,
    episodes: int,
    room_fixed: int | None = None,
    stochastic: bool = False,
) -> list[dict[str, Any]]:
    results = []
    for episode in range(1, episodes + 1):
        obs, _ = env.reset(options={"room": room_fixed} if room_fixed else None)
        agent.start_episode()
        episode_return = 0.0
        length = 0
        while True:
            obs, reward, terminated, truncated, info = env.step(agent.act(obs, explore=stochastic))
            episode_return += float(reward)
            length += 1
            if terminated or truncated:
                break
        results.append(
            {
                "episode": episode,
                "room": info.get("room_name", info["room"]),
                "skill": info.get("skill", ""),
                "difficulty": info.get("difficulty", ""),
                "reason": info["reason"],
                "is_success": bool(info["is_success"]),
                "return": episode_return,
                "length": length,
                "game_seconds": info["steps"] / 60,
                "depth": info.get("depth", 0),
            }
        )
    return results
