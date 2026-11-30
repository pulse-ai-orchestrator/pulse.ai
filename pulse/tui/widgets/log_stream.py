from __future__ import annotations

import re
import textwrap
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from rich.markup import escape
from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import Static

from pulse.history.status_labels import status_color
from pulse.tui import strings
from pulse.tui.adapters.prompt_bridge import PromptRequest, format_prompt_reply
from pulse.tui.palette import ERROR, ERROR_SOFT, LIME, LIME_MUTED, TEXT, TEXT_DIM, TEXT_MUTED
from pulse.tui.state import CockpitState, LogEntry, LogKind, PhaseStatus
from pulse.tui.widgets.prompt_dock import PromptDock
from pulse.tui.widgets.qa_card import qa_card
from pulse.tui.widgets.step_hero import StepHero, step_number

if TYPE_CHECKING:
    from typing import Unpack

    from pulse.tui.widgets.options import WidgetOptions

_SPINNER = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")
_INLINE_RE = re.compile(r"`([^`]+)`|\*\*([^*]+)\*\*|__([^_]+)__")
_ASSIST_INDENT = "  "
_ASSIST_GUTTER = "│ "
_VISIBLE_ENTRIES = 120
_KIND_WIDTH = 7
_TOOL_KINDS = frozenset(
    {LogKind.READ, LogKind.LIST, LogKind.SEARCH, LogKind.EDIT, LogKind.WRITE, LogKind.SHELL}
) | {LogKind.TOOL}
# Gutter, check mark, kind column and a space: details hang under the call's target.
_DETAIL_INDENT = " " * (2 + 2 + _KIND_WIDTH + 1)
# Stream panel border (2), horizontal padding (4) and scrollbar (1).
_PANEL_CHROME = 7
# The stream panel's own rows (border, padding, title and its gap) before any entry shows.
_STREAM_MIN_ROWS = 6
_HERO_GAP = 1
_SLOT_GAP = 1
_MIN_DOCK_ROWS = 10
# Beside the log, the dock takes at most this share of the room under the hero.
_DOCK_SHARE = 0.8


@dataclass(frozen=True)
class DockFit:
    height: int
    dense: bool
    crowded: bool


def _assistant_line(text: str) -> Text:
    line = Text()
    pos = 0
    for match in _INLINE_RE.finditer(text):
        if match.start() > pos:
            line.append(text[pos : match.start()], style=TEXT)
        code, bold_a, bold_b = match.groups()
        if code is not None:
            line.append(code, style=f"bold {LIME}")
        else:
            line.append(bold_a or bold_b or "", style=f"bold {TEXT}")
        pos = match.end()
    if pos < len(text):
        line.append(text[pos:], style=TEXT)
    if not line.plain:
        line.append(text, style=TEXT)
    return line


def format_assistant_lines(body: str, *, width: int = 72) -> list[str]:
    text = (body or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    wrap_width = max(24, width)
    lines: list[str] = []
    paragraphs = re.split(r"\n\s*\n", text)
    for index, paragraph in enumerate(paragraphs):
        chunk = " ".join(part.strip() for part in paragraph.splitlines() if part.strip())
        if not chunk:
            continue
        wrapped = textwrap.wrap(
            chunk,
            width=wrap_width,
            break_long_words=True,
            break_on_hyphens=False,
        )
        lines.extend(wrapped or [chunk])
        if index < len(paragraphs) - 1:
            lines.append("")
    return lines


class LogStream(Widget):
    can_focus = True

    def __init__(self, state: CockpitState, **kwargs: Unpack[WidgetOptions]) -> None:
        super().__init__(**kwargs)
        self._state = state
        self._fingerprint: tuple[object, ...] | None = None
        self._spin_frame = 0
        self._asking: PromptRequest | None = None

    def compose(self) -> ComposeResult:
        yield StepHero(self._state, id="step-hero")
        with Vertical(id="stream-panel"):
            with Horizontal(id="stream-top"):
                yield Static(strings.STREAM_TITLE, id="stream-title")
                yield Static("", id="stream-count")
            with VerticalScroll(id="stream-body"):
                yield Static("", id="stream-content")
        slot = Vertical(id="prompt-slot")
        slot.display = False
        yield slot

    def on_mount(self) -> None:
        self.sync_from_state(self._state, force=True)
        self.set_interval(0.08, self._tick_spinner)

    def on_resize(self) -> None:
        self.sync_from_state(self._state, force=True)
        if self._asking is not None:
            fit = self._prompt_fit(self._asking)
            self.set_class(fit.crowded, "-crowded")
            self.query_one("#prompt-slot", Vertical).styles.height = fit.height

    def show_prompt(
        self,
        request: PromptRequest,
        on_result: Callable[[object | None], None],
    ) -> None:
        slot = self.query_one("#prompt-slot", Vertical)

        def _done(result: object | None) -> None:
            def _hide() -> None:
                if slot.is_mounted:
                    slot.remove_children()
                    slot.styles.height = None
                    slot.display = False
                self._asking = None
                self.set_class(False, "-asking")
                self.set_class(False, "-crowded")
                self.query_one(StepHero).refresh_hero()

            self._state.add_qa(request.prompt, format_prompt_reply(request, result))
            self.sync_from_state(self._state, force=True)
            self.call_after_refresh(_hide)
            on_result(result)

        slot.remove_children()
        # A question outranks the large clock: the hero folds to its name and clock, and the
        # dock is sized only once that fold has been laid out.
        self._asking = request
        self.set_class(True, "-asking")
        self.query_one(StepHero).refresh_hero()

        def _mount() -> None:
            fit = self._prompt_fit(request)
            self.set_class(fit.crowded, "-crowded")
            slot.styles.height = fit.height
            slot.display = True
            slot.mount(
                PromptDock(
                    request,
                    _done,
                    step=self._asking_step(),
                    branch=self._state.branch_label,
                    dense=fit.dense,
                )
            )

        self.call_after_refresh(_mount)

    def focus_prompt(self) -> bool:
        try:
            dock = self.query_one(PromptDock)
        except NoMatches:
            return False
        dock.focus_inner()
        return True

    def _prompt_fit(self, request: PromptRequest) -> DockFit:
        """How the dock fits: full cards beside the log, dense cards, or dense without the log.

        The log yields last: it is context, the question is what blocks the run.
        """
        hero = self.query_one(StepHero).outer_size.height + _HERO_GAP
        room = max(_MIN_DOCK_ROWS, self.size.height - hero - _SLOT_GAP)
        beside_log = min(room - _STREAM_MIN_ROWS, int(room * _DOCK_SHARE))
        width = self.size.width if self.size.width > 0 else 80
        wanted = PromptDock.preferred_height(request, width)
        if wanted <= beside_log:
            return DockFit(wanted, dense=False, crowded=False)
        dense = PromptDock.preferred_height(request, width, dense=True)
        if dense <= beside_log:
            return DockFit(dense, dense=True, crowded=False)
        return DockFit(min(room, dense), dense=True, crowded=True)

    def _asking_step(self) -> str:
        """The step the question holds up: the one running, or the one on screen."""
        state = self._state
        running = [
            index for index, phase in enumerate(state.phases) if phase.status == PhaseStatus.RUNNING
        ]
        index = running[-1] if running else state.selected_phase_index
        if not 0 <= index < len(state.phases):
            return ""
        return strings.HERO_LABEL.format(
            number=step_number(state, index), name=state.phases[index].label.upper()
        )

    def _tick_spinner(self) -> None:
        if not any(entry.pending for entry in self._state.visible_entries()):
            return
        self._spin_frame = (self._spin_frame + 1) % len(_SPINNER)
        self.sync_from_state(self._state, force=True)

    def sync_from_state(self, state: CockpitState, *, force: bool = False) -> None:
        self._state = state
        fingerprint = self._state_fingerprint(state)
        content = self.query_one("#stream-content", Static)
        body = self.query_one("#stream-body", VerticalScroll)

        self.query_one(StepHero).sync_from_state(state)
        count = len(state.visible_entries())
        self.query_one("#stream-count", Static).update(strings.STREAM_COUNT.format(count=count))

        if not force and fingerprint == self._fingerprint:
            return
        self._fingerprint = fingerprint
        content.update(self._render_entries(state))
        body.scroll_end(animate=False)

    def _content_width(self) -> int:
        """Text width inside the stream panel: its border, padding and scrollbar."""
        width = self.size.width if self.size.width > 0 else 80
        return max(24, width - _PANEL_CHROME)

    @staticmethod
    def _state_fingerprint(state: CockpitState) -> tuple[object, ...]:
        entries = state.visible_entries()
        current = state.selected_nav_item()
        nav_id = current.id if current is not None else ""
        if not entries:
            return (
                0,
                "",
                0,
                False,
                nav_id,
                state.selected_phase_index,
                state.model_label,
                state.branch_label,
            )
        last = entries[-1]
        pending = any(entry.pending for entry in entries)
        return (
            len(entries),
            last.entry_id,
            len(last.body),
            last.title,
            last.detail,
            last.active,
            last.pending,
            pending,
            state.model_label,
            state.branch_label,
            nav_id,
            state.selected_phase_index,
        )

    def _render_bubble(
        self,
        entry_active: bool,
        label: str,
        body: str,
        *,
        gutter_style: str = LIME_MUTED,
        styled: bool = True,
    ) -> Text:
        output = Text()
        prefix = "▌ " if entry_active else "  "
        output.append(prefix, style=LIME if entry_active else TEXT_DIM)
        output.append(f"{label}\n", style=f"bold {TEXT}")
        lines = format_assistant_lines(body, width=max(24, self._content_width() - 4))
        if not lines:
            output.append("\n")
            return output
        for line in lines:
            output.append(_ASSIST_INDENT)
            if line:
                output.append(_ASSIST_GUTTER, style=gutter_style)
                if styled:
                    output.append_text(_assistant_line(line))
                else:
                    output.append(line, style=LIME)
            else:
                output.append(_ASSIST_GUTTER.rstrip(), style=gutter_style)
            output.append("\n")
        output.append("\n")
        return output

    def _render_assistant(self, entry_active: bool, body: str) -> Text:
        return self._render_bubble(entry_active, strings.STREAM_ASSISTANT, body)

    def _render_entries(self, state: CockpitState) -> Text:
        entries = state.visible_entries()[-_VISIBLE_ENTRIES:]
        if not entries:
            return _render_empty(state)
        output = Text()
        last = len(entries) - 1
        previous: LogKind | None = None
        index = 0
        while index <= last:
            entry = entries[index]
            if previous in _TOOL_KINDS and entry.kind not in _TOOL_KINDS:
                output.append("\n")
            answer = entries[index + 1] if index < last else None
            if (
                entry.kind == LogKind.QUESTION
                and answer is not None
                and answer.kind == LogKind.ANSWER
            ):
                output.append_text(self._render_qa(entry, answer))
                previous = LogKind.ANSWER
                index += 2
                continue
            output.append_text(self._render_entry(entry, active=entry.active or index == last))
            previous = entry.kind
            index += 1
        return output

    def _render_qa(self, question: LogEntry, answer: LogEntry) -> Text:
        """A question with its answer reads as the dock that asked it, settled."""
        card = qa_card(
            question.body or question.title,
            answer.body or answer.title,
            width=self._content_width() - len(_ASSIST_INDENT),
        )
        output = Text()
        for line in card.split("\n"):
            if line.plain:
                output.append(_ASSIST_INDENT)
                output.append_text(line)
                output.append("\n")
        output.append("\n")
        return output

    def _render_entry(self, entry: LogEntry, *, active: bool) -> Text:
        if entry.kind == LogKind.ASSISTANT:
            return self._render_assistant(active, entry.body or "")
        if entry.kind == LogKind.QUESTION:
            return self._render_bubble(active, strings.QUESTION, entry.body or entry.title)
        if entry.kind == LogKind.ANSWER:
            return self._render_bubble(
                active,
                strings.ANSWER,
                entry.body or entry.title,
                gutter_style=LIME,
                styled=False,
            )
        if entry.kind == LogKind.ERROR:
            return _render_error(entry, active=active)
        if entry.kind == LogKind.INFO:
            return _render_info(entry, active=active)
        return _render_tool(
            entry, active=active, spin=_SPINNER[self._spin_frame], width=self._content_width()
        )


def _render_empty(state: CockpitState) -> Text:
    current = state.selected_nav_item()
    settled = current is not None and current.status in {PhaseStatus.DONE, PhaseStatus.SKIPPED}
    message = strings.STREAM_NO_ACTIVITY if settled else strings.STREAM_WAITING
    output = Text()
    output.append(f"{message}\n", style=TEXT_MUTED)
    return output


def _gutter(active: bool) -> str:
    return "▌ " if active else "  "


def _render_error(entry: LogEntry, *, active: bool) -> Text:
    output = Text()
    output.append(_gutter(active), style=ERROR if active else TEXT_DIM)
    output.append(f"{strings.ERROR}\n", style=f"bold {ERROR}")
    title = entry.title.strip() or strings.STREAM_WORKFLOW_FAILURE
    output.append(f"  {escape(title)}\n", style=f"bold {ERROR_SOFT}")
    reason = entry.detail.strip()
    if reason and reason != title:
        for line in reason.splitlines():
            output.append(f"  {escape(line)}\n", style=ERROR)
    output.append("\n")
    return output


def _render_info(entry: LogEntry, *, active: bool) -> Text:
    output = Text()
    output.append(_gutter(active), style=LIME if active else TEXT_DIM)
    output.append(f"{entry.title}\n", style=TEXT_MUTED)
    output.append("\n")
    return output


# A command or a query reads from its start; a path is told apart by its end.
_CUT_AT_THE_END = frozenset({LogKind.SHELL, LogKind.SEARCH})


def _fit_target(text: str, room: int, kind: LogKind) -> str:
    if len(text) <= room:
        return text
    if kind in _CUT_AT_THE_END:
        return f"{text[: room - 1]}…"
    return f"…{text[len(text) - room + 1 :]}"


def _render_tool(entry: LogEntry, *, active: bool, spin: str, width: int) -> Text:
    """One line per call: state, kind and target; details hang below it."""
    output = Text()
    output.append(_gutter(active), style=LIME if active else TEXT_DIM)
    if entry.pending:
        output.append(f"{spin} ", style=LIME)
    else:
        output.append("✓ ", style=status_color("done"))
    output.append(f"{entry.kind.value.lower():<{_KIND_WIDTH}} ", style=TEXT_MUTED)
    target = entry.title.strip() or entry.detail.strip() or "…"
    room = max(8, width - len(_DETAIL_INDENT))
    if entry.pending and target in {"…", "..."}:
        output.append(f"{strings.STREAM_LOADING}\n", style=TEXT_MUTED)
    else:
        output.append(f"{escape(_fit_target(target, room, entry.kind))}\n", style=TEXT)
    detail = entry.detail.strip()
    if detail and detail != target:
        for line in detail.splitlines():
            output.append(
                f"{_DETAIL_INDENT}{escape(_fit_target(line, room, entry.kind))}\n", style=TEXT_DIM
            )
    return output
