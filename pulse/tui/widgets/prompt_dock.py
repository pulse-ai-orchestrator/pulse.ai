from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widget import Widget
from textual.widgets import Input, Static

from pulse.history.status_labels import status_color
from pulse.tui import strings
from pulse.tui.adapters.prompt_bridge import PromptKind, PromptRequest
from pulse.tui.palette import TEXT, TEXT_DIM, TEXT_MUTED
from pulse.tui.widgets.choice_grid import ChoiceGrid, choice_hotkeys, grid_height

if TYPE_CHECKING:
    from typing import Unpack

    from pulse.tui.widgets.options import WidgetOptions

AWAITING = status_color("awaiting_input")
_YES = "yes"
_NO = "no"
# Border (2), head and rule (2), body padding (2), gap under the question (1), foot (1).
_DOCK_CHROME_ROWS = 8
_INPUT_ROWS = 3
_DOCK_PADDING = 6


def _confirm_choices() -> list[tuple[str, str]]:
    return [(_YES, strings.PROMPT_CONFIRM_YES), (_NO, strings.PROMPT_CONFIRM_NO)]


def _hint(kind: PromptKind) -> str:
    return {
        PromptKind.SELECT: strings.PROMPT_HINT_SELECT,
        PromptKind.MULTI_SELECT: strings.PROMPT_HINT_MULTI_SELECT,
        PromptKind.CONFIRM: strings.PROMPT_HINT_SELECT,
        PromptKind.TEXT: strings.PROMPT_HINT_TEXT,
    }[kind]


def question_text(prompt: str) -> Text:
    """The question stands out; lines after it read as its context."""
    head, _newline, rest = prompt.strip().partition("\n")
    text = Text()
    text.append(head, style=f"bold {TEXT}")
    if rest.strip():
        text.append(f"\n{rest.strip()}", style=TEXT_MUTED)
    return text


class PromptDock(Widget):
    can_focus = True
    BINDINGS = [
        ("escape", "cancel", strings.PROMPT_BINDING_CANCEL),
    ]

    def __init__(
        self,
        request: PromptRequest,
        on_result: Callable[[object | None], None],
        *,
        step: str = "",
        branch: str = "",
        dense: bool = False,
        **kwargs: Unpack[WidgetOptions],
    ) -> None:
        super().__init__(**kwargs)
        self._request = request
        self._on_result: Callable[[object | None], None] | None = on_result
        self._step = step
        self._branch = branch
        self._dense = dense
        self._answered = False

    @staticmethod
    def preferred_height(request: PromptRequest, width: int, *, dense: bool = False) -> int:
        """Rows the dock wants at `width`, so the stream can make room before mounting it."""
        inner = max(24, width - _DOCK_PADDING)
        question = question_text(request.prompt).plain.splitlines() or [""]
        question_rows = sum(max(1, -(-len(line) // inner)) for line in question)
        if request.kind == PromptKind.TEXT:
            body = _INPUT_ROWS
        else:
            labels = [label for _id, label in _dock_choices(request)]
            body = grid_height(labels, inner, dense=dense)
        return _DOCK_CHROME_ROWS + question_rows + body

    def compose(self) -> ComposeResult:
        with Horizontal(id="prompt-head"):
            yield Static(self._title(), classes="prompt-title")
            yield Static(self._step, classes="prompt-step")
        with VerticalScroll(id="prompt-body"):
            yield Static(question_text(self._request.prompt), classes="prompt-text")
            if self._request.kind == PromptKind.TEXT:
                default = str(self._request.default or "")
                yield Input(
                    value=default, placeholder=strings.PROMPT_INPUT_PLACEHOLDER, id="prompt-input"
                )
            else:
                yield ChoiceGrid(
                    _dock_choices(self._request),
                    multiple=self._request.kind == PromptKind.MULTI_SELECT,
                    dense=self._dense,
                    start=self._start(),
                    id="prompt-options",
                )
        with Horizontal(id="prompt-foot"):
            yield Static(self._shell(), classes="prompt-shell")
            yield Static(_hint(self._request.kind), classes="prompt-hint")

    def on_mount(self) -> None:
        self.focus_inner()

    def focus_inner(self) -> None:
        if self._request.kind == PromptKind.TEXT:
            self.query_one("#prompt-input", Input).focus()
            return
        self.query_one("#prompt-options", ChoiceGrid).focus()

    def hotkeys(self) -> dict[str, int]:
        """Map key → option index, read from the label shown on screen.

        Options are labelled `A)`, `B)`, `C)`
        ([pulse.replies.ask_question.format_option_label]); deriving keys from
        the label guarantees the key always matches the visible text. Labels
        without an `X)` prefix get no hotkey.
        """
        return choice_hotkeys(self._request.choices)

    def action_cancel(self) -> None:
        self._finish(None)

    @on(ChoiceGrid.Picked)
    def on_choice_picked(self, event: ChoiceGrid.Picked) -> None:
        event.stop()
        if self._request.kind == PromptKind.CONFIRM:
            self._finish(event.option_id == _YES)
            return
        self._finish(event.option_id or None)

    @on(ChoiceGrid.Submitted)
    def on_choices_submitted(self, event: ChoiceGrid.Submitted) -> None:
        event.stop()
        self._finish(event.option_ids)

    @on(Input.Submitted, "#prompt-input")
    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self._finish(event.value)

    def _title(self) -> Text:
        title = Text("● ", style="bold")
        title.append(strings.PROMPT_AWAITING)
        name = self._request.title or strings.PROMPT_DEFAULT_TITLE
        title.append(f"  ·  {name.upper()}")
        return title

    def _shell(self) -> Text:
        """The dock's last line reads as a prompt waiting at the shell."""
        shell = Text()
        shell.append(strings.PROMPT_SHELL_NAME, style=TEXT)
        if self._branch:
            shell.append(" on ", style=TEXT_DIM)
            shell.append(self._branch, style=TEXT_MUTED)
        shell.append(f"  {strings.PROMPT_SHELL_STATE}  ", style=f"bold {AWAITING}")
        shell.append("$ ", style=TEXT_DIM)
        return shell

    def _start(self) -> int:
        if self._request.kind == PromptKind.CONFIRM:
            return 1 if self._request.default is False else 0
        return 0

    def _finish(self, result: object | None) -> None:
        if self._answered:
            return
        self._answered = True
        callback = self._on_result
        self._on_result = None
        if callback is not None:
            callback(result)


def _dock_choices(request: PromptRequest) -> list[tuple[str, str]]:
    return _confirm_choices() if request.kind == PromptKind.CONFIRM else request.choices
