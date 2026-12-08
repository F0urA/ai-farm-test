"""Autonomy ceiling. An agent cannot loosen the farm-wide mode."""

from aifarm.domain.enums import AUTONOMY_RANK, Autonomy


def effective_autonomy(global_mode: Autonomy, agent_mode: Autonomy) -> Autonomy:
    global_mode = Autonomy(global_mode)
    agent_mode = Autonomy(agent_mode)
    if AUTONOMY_RANK[global_mode] <= AUTONOMY_RANK[agent_mode]:
        return global_mode
    return agent_mode


def writes_allowed(mode: Autonomy) -> bool:
    return Autonomy(mode) is not Autonomy.ADVISORY
