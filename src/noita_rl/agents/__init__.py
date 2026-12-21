import importlib
import pkgutil

from noita_rl.agents.base import Agent, Transition
from noita_rl.agents.registry import agent_class, available_agents, load_agent, register_agent

__all__ = [
    "Agent",
    "Transition",
    "agent_class",
    "available_agents",
    "load_agent",
    "register_agent",
]

for _module in pkgutil.iter_modules(__path__):
    if _module.name not in ("base", "registry"):
        importlib.import_module(f"{__name__}.{_module.name}")
