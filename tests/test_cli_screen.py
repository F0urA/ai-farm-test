"""The session layout stays inside the terminal after a resize."""

from rich.table import Table

from aifarm.cli.render import side_width, status_fragments, welcome_lines
from aifarm.cli.screen import RichBlock


def _facts() -> dict:
    return {
        "version": "0.5.1",
        "backend": "Connected (ok)",
        "backend_short": "connected",
        "worker": "alive",
        "profile": "auto",
        "agents": "1 active / 3 total",
        "agents_short": "1/3",
        "tasks": "0 running / 1 queued",
        "tasks_short": "0",
        "model": "tiny",
        "model_short": "tiny",
        "connection": "local",
        "kill": "off",
        "approvals": 0,
    }


def _width(line) -> int:
    return sum(len(text) for _, text in line)


def test_welcome_fits_every_terminal_size():
    sizes = [(30, 8), (40, 12), (64, 16), (80, 24), (120, 40), (200, 50)]
    for width, height in sizes:
        lines = welcome_lines(width, height, _facts())
        assert len(lines) == height
        assert all(_width(line) <= width for line in lines)
        assert any("aifarm" in text for line in lines for _, text in line)
        assert all("\n" not in text for line in lines for _, text in line)


def test_welcome_uses_a_card_only_when_it_fits():
    wide = welcome_lines(100, 30, _facts())
    narrow = welcome_lines(40, 12, _facts())
    assert any("┌" in text for line in wide for _, text in line)
    assert all("┌" not in text for line in narrow for _, text in line)


def test_status_line_drops_parts_instead_of_overflowing():
    facts = _facts()
    narrow = status_fragments(24, facts, show_model=True)
    assert 0 < _width(narrow) <= 24
    wide = status_fragments(100, facts, show_model=True)
    assert _width(wide) <= 100
    assert any(text == "tiny" for _, text in wide)
    facts["kill"] = "ON"
    warned = status_fragments(80, facts, show_model=False)
    assert any(style == "class:warn" and "kill ON" in text for style, text in warned)


def test_model_moves_off_the_input_row_when_the_terminal_is_narrow():
    assert side_width(60, "tiny") == 0
    assert side_width(100, "tiny") > 0
    assert side_width(100, "") == 0


def test_table_is_clipped_again_at_the_new_width():
    grid = Table(title="Agents", expand=True)
    for name in ["Name", "Id", "Type", "Model", "Desired", "Actual", "Task", "Tokens", "Cost", "Error"]:
        grid.add_column(name, overflow="fold")
    grid.add_row(*["detail" for _ in range(10)])
    block = RichBlock((grid,), {"highlight": False}, no_color=True)
    for width in (32, 48, 80, 140):
        lines = block.lines(width)
        assert lines
        assert all(_width(line) <= width for line in lines)
