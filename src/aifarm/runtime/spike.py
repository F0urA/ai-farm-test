"""Small graphs used to check LangGraph itself, separate from farm policy."""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt


class StepState(TypedDict, total=False):
    step: int
    marker: str


def build_pause_graph(checkpointer):
    def first(state: StepState) -> dict:
        interrupt({"reason": "pause"})
        return {"step": 1, "marker": state.get("marker", "")}

    def second(state: StepState) -> dict:
        return {"step": state.get("step", 0) + 1, "marker": state.get("marker", "") + ":resumed"}

    builder = StateGraph(StepState)
    builder.add_node("first", first)
    builder.add_node("second", second)
    builder.add_edge(START, "first")
    builder.add_edge("first", "second")
    builder.add_edge("second", END)
    return builder.compile(checkpointer=checkpointer)
