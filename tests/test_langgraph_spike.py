"""Proves the runtime library can overlap work, pause, and resume. Not a farm test."""

import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from aifarm.runtime.spike import build_pause_graph


def test_two_graphs_overlap():
    barrier = threading.Barrier(2)
    seen = []

    class State(dict):
        pass

    def work(state):
        barrier.wait(timeout=5)
        seen.append(state["name"])
        return {"name": state["name"]}

    def make(name):
        builder = StateGraph(dict)
        builder.add_node("work", work)
        builder.add_edge(START, "work")
        builder.add_edge("work", END)
        graph = builder.compile(checkpointer=MemorySaver())
        graph.invoke({"name": name}, {"configurable": {"thread_id": name}})

    threads = [threading.Thread(target=make, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
        assert not thread.is_alive()
    assert sorted(seen) == ["a", "b"]


def test_pause_resumes_from_sqlite_checkpoint(tmp_path: Path):
    db_path = tmp_path / "checkpoints.sqlite"
    connection = sqlite3.connect(db_path, check_same_thread=False)
    saver = SqliteSaver(connection)
    graph = build_pause_graph(saver)
    config = {"configurable": {"thread_id": "task-1"}}
    graph.invoke({"step": 0, "marker": "start"}, config)
    paused = graph.get_state(config)
    assert paused.next
    connection.close()

    script = Path(__file__).with_name("resume_checkpoint.py")
    completed = subprocess.run(
        [sys.executable, str(script), str(db_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert "step=2" in completed.stdout
