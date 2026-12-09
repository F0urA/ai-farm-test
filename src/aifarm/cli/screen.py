"""Full-screen session. The layout is painted again when the terminal changes size."""

from __future__ import annotations

from prompt_toolkit.application import Application
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.data_structures import Point
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import ANSI, to_formatted_text
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings, merge_key_bindings
from prompt_toolkit.key_binding.defaults import load_key_bindings
from prompt_toolkit.layout import BufferControl, ConditionalContainer, Float, FloatContainer, HSplit, Layout, VSplit, Window
from prompt_toolkit.layout.controls import FormattedTextControl, UIContent, UIControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.layout.processors import Processor, Transformation
from prompt_toolkit.styles import Style
from prompt_toolkit.widgets import SearchToolbar
from rich.console import Console

from aifarm.cli.config import config_dir
from aifarm.cli.render import side_width, status_fragments, welcome_lines, wrap_text
from aifarm.cli.sanitize import plain


class RecordingConsole:
    """Rich prints become blocks. They are drawn again at the new width on resize."""

    def __init__(self, screen: "FarmScreen") -> None:
        self.screen = screen
        self.is_terminal = True

    @property
    def no_color(self) -> bool:
        return self.screen.shell.no_color

    @property
    def width(self) -> int:
        app = getattr(self.screen.shell, "_app", None)
        if app is not None:
            try:
                return int(app.output.get_size().columns)
            except Exception:
                pass
        import shutil

        return shutil.get_terminal_size((80, 24)).columns

    def print(self, *objects, **kwargs) -> None:
        self.screen.blocks.append(RichBlock(objects, kwargs, no_color=self.no_color))
        self.screen.touch()

    def print_json(self, data=None, **kwargs) -> None:
        import json

        self.print(json.dumps(data, ensure_ascii=False, indent=2, default=str), markup=False, highlight=False)

    def print_exception(self, **kwargs) -> None:
        import traceback

        self.print(traceback.format_exc(), markup=False, highlight=False)

    def clear(self) -> None:
        self.screen.blocks.clear()
        self.screen.touch()


class TextBlock:
    def __init__(self, text: str, style: str = "") -> None:
        self.text = text
        self.style = style

    def lines(self, width: int) -> list[list[tuple[str, str]]]:
        style = f"class:{self.style}" if self.style else ""
        prefix = "› " if self.style == "user" else ""
        room = max(width - len(prefix), 1)
        wrapped = wrap_text(self.text, room)
        rows = []
        for index, line in enumerate(wrapped):
            head = prefix if index == 0 else " " * len(prefix)
            rows.append([(style, head + line)])
        return rows or [[(style, "")]]


class RichBlock:
    def __init__(self, objects: tuple, kwargs: dict, *, no_color: bool) -> None:
        self.objects = objects
        self.kwargs = dict(kwargs)
        self.no_color = no_color

    def lines(self, width: int) -> list[list[tuple[str, str]]]:
        console = Console(
            width=max(width, 20),
            force_terminal=not self.no_color,
            no_color=self.no_color,
            highlight=False,
            color_system=None if self.no_color else "standard",
        )
        with console.capture() as capture:
            console.print(*self.objects, **self.kwargs)
        return ansi_lines(capture.get(), width)


class TranscriptControl(UIControl):
    def __init__(self, screen: "FarmScreen") -> None:
        self.screen = screen

    def create_content(self, width: int, height: int) -> UIContent:
        lines = self.screen.body_lines(width, height)
        count = len(lines)
        cursor_y = 0 if not self.screen.blocks else max(count - 1, 0)

        def get_line(index: int) -> list[tuple[str, str]]:
            if 0 <= index < count:
                return lines[index]
            return []

        return UIContent(
            get_line=get_line,
            line_count=max(count, 1),
            cursor_position=Point(0, cursor_y),
            show_cursor=False,
        )

    def is_focusable(self) -> bool:
        return False


class EmptyHint(Processor):
    def apply_transformation(self, transformation_input):
        if transformation_input.document.text or transformation_input.lineno != 0:
            return Transformation(fragments=transformation_input.fragments)
        return Transformation(fragments=[("class:placeholder", "Ask the orchestrator")])


class FarmScreen:
    def __init__(self, shell) -> None:
        self.shell = shell
        self.blocks: list = []
        self.console = RecordingConsole(self)
        self.buffer: Buffer | None = None
        self._app: Application | None = None

    def touch(self) -> None:
        if self._app is not None:
            self._app.invalidate()

    def paint(self) -> None:
        app = self._app
        if app is not None and getattr(app, "_is_running", False):
            app._redraw()

    def body_lines(self, width: int, height: int) -> list[list[tuple[str, str]]]:
        safe = max(int(width) - 1, 1)
        if not self.blocks:
            return welcome_lines(width, height, self.shell.cached_facts())
        rows: list[list[tuple[str, str]]] = []
        for block in self.blocks:
            try:
                piece = block.lines(safe)
            except Exception as exc:
                piece = [[("class:warn", str(exc)[:safe])]]
            if rows and piece:
                rows.append([])
            rows.extend(piece or [[]])
        return [_clip_line(line, safe) for line in rows] or [[]]

    def show_user(self, text: str) -> None:
        self.blocks.append(TextBlock(plain(text, secrets=self.shell.secrets), "user"))
        self.touch()

    def run(self) -> None:
        from aifarm.cli.repl import _options

        shell = self.shell
        shell.facts()
        history = FileHistory(str(config_dir() / "history"))

        class FarmCompleter(Completer):
            def get_completions(self, document, complete_event):
                text = document.text_before_cursor
                if not text.startswith("/"):
                    return
                if " " not in text:
                    for spec in shell.registry.matching(text[1:]):
                        yield Completion("/" + spec.name, start_position=-len(text), display_meta="" if spec.available else "no")
                    return
                command = text.split()[0][1:]
                word = "" if text.endswith(" ") else text.split()[-1]
                for option in _options(shell, command):
                    if str(option).startswith(word):
                        yield Completion(str(option), start_position=-len(word))

        search = SearchToolbar(ignore_case=True)
        self.buffer = Buffer(
            multiline=True,
            completer=FarmCompleter(),
            complete_while_typing=False,
            history=history,
            enable_history_search=True,
        )
        control = BufferControl(
            buffer=self.buffer,
            input_processors=[EmptyHint()],
            search_buffer_control=search.control,
            include_default_input_processors=True,
            focusable=True,
        )
        input_window = Window(control, wrap_lines=True, dont_extend_height=True)

        def composer_height():
            columns = self._columns()
            side = side_width(columns, str(shell.cached_facts().get("model_short") or ""))
            text_width = max(columns - len(shell.prompt_text()) - side - 1, 8)
            text = self.buffer.text
            rows = 0
            for raw in text.split("\n") if text else [""]:
                rows += max(1, (len(raw) + text_width - 1) // text_width) if raw else 1
            return Dimension.exact(min(max(rows, 1), 6))

        def show_side() -> bool:
            facts = shell.cached_facts()
            return side_width(self._columns(), str(facts.get("model_short") or "")) > 0

        prompt_window = Window(
            FormattedTextControl(lambda: [("class:prompt", shell.prompt_text())]),
            width=lambda: Dimension.exact(max(len(shell.prompt_text()), 2)),
            dont_extend_width=True,
        )
        model_window = ConditionalContainer(
            Window(
                FormattedTextControl(self._model_line),
                width=lambda: Dimension.exact(side_width(self._columns(), str(shell.cached_facts().get("model_short") or ""))),
                dont_extend_width=True,
            ),
            filter=Condition(show_side),
        )
        root = FloatContainer(
            content=HSplit(
                [
                    Window(TranscriptControl(self), wrap_lines=False, always_hide_cursor=True),
                    Window(height=1, content=FormattedTextControl(self._rule), dont_extend_height=True),
                    VSplit([prompt_window, input_window, model_window], height=composer_height),
                    search,
                    Window(height=1, content=FormattedTextControl(self._status), dont_extend_height=True),
                ]
            ),
            floats=[Float(xcursor=True, ycursor=True, content=CompletionsMenu(max_height=8))],
        )
        bindings = KeyBindings()

        @bindings.add("enter", eager=True, filter=Condition(lambda: self.buffer.complete_state is None))
        def _submit(event) -> None:
            self._submit(event)

        @bindings.add("escape", "enter", eager=True)
        def _newline(event) -> None:
            self.buffer.insert_text("\n")

        @bindings.add("c-c", eager=True)
        def _cancel(event) -> None:
            if self.buffer.text:
                self.buffer.reset()
            shell.note("Input cancelled. The farm was not stopped.")

        @bindings.add("c-d", eager=True)
        def _close(event) -> None:
            if self.buffer.text:
                self.buffer.delete()
                return
            event.app.exit()

        style = Style.from_dict({} if shell.no_color else _COLORS)
        app = Application(
            layout=Layout(root, focused_element=input_window),
            key_bindings=merge_key_bindings([load_key_bindings(), bindings]),
            style=style,
            full_screen=True,
            mouse_support=False,
        )
        self._app = app
        shell._app = app
        shell._screen = self
        try:
            app.run()
        except KeyboardInterrupt:
            shell.note("Input cancelled. The farm was not stopped.")
        finally:
            shell._app = None
            self._app = None

    def _submit(self, event) -> None:
        from aifarm.cli.handlers import dispatch
        from aifarm.cli.sessions import remember_command

        text = self.buffer.text
        if not str(text).strip():
            return
        self.buffer.append_to_history()
        self.buffer.reset()
        self.show_user(str(text))
        shell = self.shell
        if shell.session is not None:
            remember_command(shell.session, str(text), shell.secrets)
        self.paint()
        if str(text).lstrip().startswith("/"):
            if not dispatch(shell, str(text)):
                event.app.exit()
            return
        shell.chat(str(text))

    def _columns(self) -> int:
        if self._app is None:
            return 80
        return int(self._app.output.get_size().columns)

    def _rule(self):
        return [("class:frame", "─" * max(self._columns() - 1, 1))]

    def _status(self):
        facts = self.shell.cached_facts()
        model = str(facts.get("model_short") or "")
        return status_fragments(self._columns(), facts, show_model=side_width(self._columns(), model) == 0)

    def _model_line(self):
        model = str(self.shell.cached_facts().get("model_short") or "")
        room = side_width(self._columns(), model)
        if room <= 1:
            return []
        shown = model[: room - 1]
        return [("class:dim", shown.rjust(room - 1))]


def ansi_lines(text: str, width: int) -> list[list[tuple[str, str]]]:
    cleaned = text.replace("\r\n", "\n").replace("\r", "")
    fragments = to_formatted_text(ANSI(cleaned))
    lines: list[list[tuple[str, str]]] = [[]]
    for style, chunk in fragments:
        pieces = chunk.split("\n")
        for index, piece in enumerate(pieces):
            if index:
                lines.append([])
            if piece:
                lines[-1].append((style, piece))
    if lines and lines[-1] == []:
        lines.pop()
    return [_clip_line(line, max(width, 1)) for line in lines if line is not None]


def _clip_line(line: list[tuple[str, str]], width: int) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    used = 0
    for style, chunk in line:
        if used >= width:
            break
        if used + len(chunk) <= width:
            out.append((style, chunk))
            used += len(chunk)
            continue
        out.append((style, chunk[: width - used]))
        break
    return out


_COLORS = {
    "title": "bold",
    "accent": "#e6c07b",
    "dim": "#8a8a8a",
    "text": "",
    "frame": "#5c5c5c",
    "status": "#9a9a9a",
    "warn": "#e6c07b",
    "prompt": "#e6c07b",
    "placeholder": "#6f6f6f",
    "user": "bold",
    "completion-menu": "bg:#2a2a2a #e8e8e8",
    "completion-menu.completion.current": "bg:#3d3d3d #ffffff",
}
