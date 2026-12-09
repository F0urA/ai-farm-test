"""Token and cost checks run before a model call. The model does not enforce them."""

from uuid import UUID

from aifarm.domain.errors import BudgetExceeded
from aifarm.domain.schemas import Agent, Task
from aifarm.storage.store import FarmStore


def remaining_tokens(store: FarmStore, agent: Agent, task: Task) -> int:
    agent_used = store.usage_for_agent(agent.id).prompt_tokens + store.usage_for_agent(agent.id).completion_tokens
    task_used = store.usage_for_task(task.id).prompt_tokens + store.usage_for_task(task.id).completion_tokens
    task_limit = int(task.input.get("token_limit", agent.token_limit))
    farm_limit = store.get_flag("farm_token_limit")
    farm_remaining = None
    if isinstance(farm_limit, int):
        farm_used = store.usage_for_farm()
        farm_remaining = farm_limit - (farm_used.prompt_tokens + farm_used.completion_tokens)
    remaining = min(agent.token_limit - agent_used, task_limit - task_used)
    if farm_remaining is not None:
        remaining = min(remaining, farm_remaining)
    usage = store.usage_for_agent(agent.id)
    if agent.budget_limit_micro:
        if usage.unknown_cost_calls:
            raise BudgetExceeded("provider did not return a cost; refusing to treat it as zero")
        if usage.cost_known_micro >= agent.budget_limit_micro:
            return 0
    return max(remaining, 0)


def call_budget(store: FarmStore, agent: Agent, task: Task) -> int:
    remaining = remaining_tokens(store, agent, task)
    if remaining <= 0:
        raise BudgetExceeded("token or cost limit reached")
    return min(agent.per_call_token_cap, remaining)


def record_usage(
    store: FarmStore,
    *,
    agent_id: UUID,
    task_id: UUID,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cost_micro: int | None = None,
) -> None:
    store.add_usage(
        agent_id=agent_id,
        task_id=task_id,
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cost_micro=cost_micro,
    )
