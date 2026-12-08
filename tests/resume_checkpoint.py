"""Resume a paused LangGraph thread in a new process."""

import sqlite3
import sys

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from aifarm.runtime.spike import build_pause_graph


def main() -> None:
    connection = sqlite3.connect(sys.argv[1], check_same_thread=False)
    graph = build_pause_graph(SqliteSaver(connection))
    config = {"configurable": {"thread_id": "task-1"}}
    result = graph.invoke(Command(resume=True), config)
    print(f"step={result['step']}")
    print(result["marker"])


if __name__ == "__main__":
    main()
