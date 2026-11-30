from __future__ import annotations

import time
from typing import TYPE_CHECKING

from rich.text import Text
from textual.app import ComposeResult
from textual.css.query import NoMatches
from textual.events import Click
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Static

from pulse.history.events import format_tokens
from pulse.history.status_labels import normalize, status_color, status_icon, status_label
from pulse.tui import strings
from pulse.tui.palette import (
    CARD,
    CARD_BORDER,
    LIME,
    RAISED,
    TEXT,
    TEXT_DIM,
    TEXT_MUTED,
)
from pulse.tui.state import (
    NAV_PHASE,
    SETTLED,
    CockpitState,
    PhaseItem,
    PhaseStatus,
    group_display_status,
    group_status,
)

if TYPE_CHECKING:
    from typing import Unpack

    from pulse.tui.widgets.options import WidgetOptions


class NavSelected(Message):
    def __init__(self, kind: str, index: int) -> None:
        super().__init__()
        self.kind = kind
        self.index = index


PhaseSelected = NavSelected

# Before the first layout the widget has no width; render for the narrowest sidebar.
_FALLBACK_WIDTH = 28
_NO_CLOCK = "–"
_CONNECTOR = "┊"
# The connector hangs under the step number: border, padding, then two digits.
_CONNECTOR_COLUMN = 3
# Under the step name: the number and its gap.
_NAME_INDENT = "    "
# A fan-out task keeps at least this much of its name before its tokens show.
_TASK_NAME_MIN = 8
# States that need the eye: their card is outlined in the state's color.
_LIVE = frozenset({"running", "awaiting_input", "failed", "blocked"})


def _fit(label: str, room: int) -> str:
    room = max(4, room)
    return label if len(label) <= room else f"{label[: room - 1]}…"


def _status_text(status: str) -> Text:
    """Icon and status in words: the icon keeps its color, the words go quiet when settled."""
    quiet = status in {PhaseStatus.DONE.value, PhaseStatus.SKIPPED.value, "pending"}
    icon_style = TEXT_DIM if status == "pending" else status_color(status)
    text = Text(f"{status_icon(status)} ", style=icon_style)
    text.append(status_label(status), style=TEXT_DIM if quiet else status_color(status))
    return text


def _number_style(status: PhaseStatus, shown: str) -> str:
    if status in SETTLED:
        return LIME
    if status == PhaseStatus.PENDING:
        return TEXT_DIM
    return f"bold {status_color(shown)}"


def _clock_style(item: PhaseItem, shown: str, ticking: bool) -> str:
    if not ticking:
        return TEXT_DIM
    if item.status in SETTLED:
        return TEXT_MUTED
    return f"bold {status_color(shown)}"


def _name_style(item: PhaseItem, *, selected: bool) -> str:
    if selected:
        return f"bold {TEXT}"
    if item.status == PhaseStatus.PENDING:
        return TEXT_MUTED
    return TEXT


def _border_style(shown: str, *, selected: bool, focused: bool) -> str:
    """Lime frames the selection; a live step is outlined in its own color."""
    if selected and focused:
        return LIME
    if normalize(shown) in _LIVE:
        return status_color(shown)
    if selected:
        return TEXT_DIM
    return CARD_BORDER


class _Card:
    """A rounded box drawn line by line, `width` cells wide."""

    def __init__(self, width: int, border: str) -> None:
        self.width = width
        self.border = border

    @property
    def room(self) -> int:
        """Cells between the borders, less one of padding on each side."""
        return self.width - 4

    def edge(self, *, top: bool) -> Text:
        left, right = ("╭", "╮") if top else ("╰", "╯")
        line = Text()
        line.append(f"{left}{'─' * (self.width - 2)}{right}", style=self.border)
        line.append("\n")
        return line

    def row(
        self,
        left: Text,
        right: Text,
        fill: str,
        marker: Text | None = None,
        *,
        keep_right: bool = False,
    ) -> Text:
        """`left` and `right` pushed to the card's inner edges, painted on `fill`.

        When both do not fit, `right` gives way, so the border never breaks;
        with `keep_right`, `left` is cut short instead.
        """
        if left.cell_len + right.cell_len + 1 > self.room:
            if keep_right and right.cell_len + 1 < self.room:
                left = left.copy()
                left.truncate(self.room - right.cell_len - 1, overflow="ellipsis")
            else:
                right = Text()
        if left.cell_len > self.room:
            left = left.copy()
            left.truncate(self.room, overflow="ellipsis")
        inner = Text()
        inner.append_text(marker if marker is not None else Text(" "))
        inner.append_text(left)
        inner.append(" " * (self.room - left.cell_len - right.cell_len))
        inner.append_text(right)
        inner.append(" ")
        inner.stylize(f"on {fill}")
        line = Text()
        line.append("│", style=self.border)
        line.append_text(inner)
        line.append("│\n", style=self.border)
        return line


def _spent(phases: list[PhaseItem]) -> int | None:
    """Tokens the steps used, as their agents last reported; `None` before any report."""
    readings = [phase.context.used for phase in phases if phase.context is not None]
    return sum(readings) if readings else None


def _tokens_text(tokens: int | None, *, unit: bool = True) -> Text:
    """`42k tok`: the count stands out, the unit stays quiet."""
    if tokens is None:
        return Text()
    text = Text(format_tokens(tokens), style=f"bold {TEXT_MUTED}")
    if unit:
        text.append(strings.SIDEBAR_TOKENS_UNIT, style=TEXT_DIM)
    return text


def _connector(*, lit: bool) -> Text:
    link = Text(" " * _CONNECTOR_COLUMN)
    link.append(_CONNECTOR, style=LIME if lit else TEXT_DIM)
    link.append("\n")
    return link


class PhaseSidebar(Widget):
    can_focus = True
    selected_index: reactive[int] = reactive(0)

    def __init__(self, state: CockpitState, **kwargs: Unpack[WidgetOptions]) -> None:
        super().__init__(**kwargs)
        self._state = state
        self._slots: list[tuple[int, int, str, int]] = []

    def compose(self) -> ComposeResult:
        yield Static(strings.SIDEBAR_TITLE, id="phase-title")
        yield Static("", id="phase-content")

    def on_mount(self) -> None:
        self.refresh_phases()
        self.set_interval(0.25, self.refresh_phases)

    def refresh_phases(self) -> None:
        content = self.query_one("#phase-content", Static)
        content.update(self._render_phases(self._state))

    def sync_from_state(self, state: CockpitState) -> None:
        self._state = state
        self.selected_index = state._selected_nav_index()
        self.refresh_phases()

    def on_click(self, event: Click) -> None:
        if not self._state.phases:
            return
        try:
            content = self.query_one("#phase-content", Static)
        except NoMatches:
            return
        y = event.screen_y - content.region.y
        if y < 0:
            return
        for start, end, kind, index in self._slots:
            if start <= y <= end:
                event.stop()
                self.post_message(NavSelected(kind, index))
                return

    def _width(self) -> int:
        width = self.scrollable_content_region.width
        return width if width > 0 else _FALLBACK_WIDTH

    def _render_phases(self, state: CockpitState) -> Text:
        output = Text()
        self._slots = []
        now = time.monotonic()
        line = 0
        if not state.phases:
            output.append(f"{strings.SIDEBAR_NO_STEPS}\n", style=TEXT_MUTED)
            return output

        groups = state.phase_groups()
        for number, (key, members) in enumerate(groups, start=1):
            last = number == len(groups)
            if key:
                card = self._render_group(state, key, members, number=number, now=now)
                first_index = members[0][0]
                self._slots.append((line, line + 2, NAV_PHASE, first_index))
                for row, (index, _phase) in enumerate(members):
                    self._slots.append((line + 3 + row, line + 3 + row, NAV_PHASE, index))
                settled = all(phase.status in SETTLED for _index, phase in members)
            else:
                index, phase = members[0]
                card = self._render_item(
                    state,
                    phase,
                    selected=index == state.selected_phase_index,
                    now=now,
                    number=number,
                    connector=False,
                )
                self._slots.append((line, line + 3, NAV_PHASE, index))
                settled = phase.status in SETTLED
            output.append_text(card)
            line += len(card.plain.splitlines())
            if not last:
                output.append_text(_connector(lit=settled))
                line += 1
        return output

    def _render_group(
        self,
        state: CockpitState,
        key: str,
        members: list[tuple[int, PhaseItem]],
        *,
        number: int,
        now: float,
    ) -> Text:
        """A fan-out as one card: the step, its most urgent status, then a row per task."""
        phases = [phase for _index, phase in members]
        status = group_status(phases)
        shown = group_display_status(phases)
        done = sum(1 for phase in phases if phase.status in SETTLED)
        selected = any(index == state.selected_phase_index for index, _phase in members)
        focused = selected and state.focus_target == "phases"
        card = _Card(self._width(), _border_style(shown, selected=selected, focused=focused))

        head = Text(f"{number:02d}  ", style=_number_style(status, shown))
        count = Text(f"{done}/{len(members)}", style=f"bold {TEXT}")
        room = card.room - head.cell_len - count.cell_len - 1
        head.append(_fit(state.base_step_label(key) or key, room), style=f"bold {TEXT}")

        output = card.edge(top=True)
        output.append_text(card.row(head, count, CARD))
        output.append_text(
            card.row(
                Text(_NAME_INDENT).append_text(_status_text(shown)),
                _tokens_text(_spent(phases)),
                CARD,
                keep_right=True,
            )
        )
        for position, (index, phase) in enumerate(members):
            chosen = index == state.selected_phase_index
            output.append_text(
                self._render_task(
                    card,
                    phase,
                    selected=chosen,
                    focused=chosen and state.focus_target == "phases",
                    last=position == len(members) - 1,
                    now=now,
                )
            )
        output.append_text(card.edge(top=False))
        return output

    def _render_task(
        self,
        card: _Card,
        item: PhaseItem,
        *,
        selected: bool,
        focused: bool,
        last: bool,
        now: float,
    ) -> Text:
        """One fan-out task on one line: its branch, its light, its name, its tokens and clock.

        The tokens step aside when they would leave the name too short to read.
        """
        shown = item.display_status()
        left = Text(" ")
        left.append("└ " if last else "├ ", style=TEXT_DIM)
        left.append(
            f"{status_icon(shown)} ",
            style=TEXT_DIM if shown == "pending" else status_color(shown),
        )
        elapsed = item.elapsed_label(now)
        clock = Text(elapsed or _NO_CLOCK, style=_clock_style(item, shown, bool(elapsed)))
        right = clock
        tokens = _tokens_text(_spent([item]), unit=False)
        if tokens.cell_len:
            with_tokens = tokens + Text("  ") + clock
            if card.room - left.cell_len - with_tokens.cell_len - 1 >= _TASK_NAME_MIN:
                right = with_tokens
        room = card.room - left.cell_len - right.cell_len - 1
        left.append(_fit(self._task_label(item), room), style=_name_style(item, selected=selected))
        marker = Text("▎", style=LIME) if focused else None
        return card.row(left, right, RAISED if selected else CARD, marker)

    def _render_item(
        self,
        state: CockpitState,
        item: PhaseItem,
        *,
        selected: bool,
        now: float,
        number: int = 0,
        connector: bool = True,
    ) -> Text:
        """A step as a card: number, name and clock; under the name, its status and tokens."""
        shown = item.display_status()
        focused = selected and state.focus_target == "phases"
        card = _Card(self._width(), _border_style(shown, selected=selected, focused=focused))
        fill = RAISED if selected else CARD

        head = Text()
        if number:
            head.append(f"{number:02d}  ", style=_number_style(item.status, shown))
        elapsed = item.elapsed_label(now)
        clock = Text(elapsed or _NO_CLOCK, style=_clock_style(item, shown, bool(elapsed)))
        rounds = f" ×{item.rounds}" if item.rounds > 1 else ""
        room = card.room - head.cell_len - clock.cell_len - len(rounds) - 1
        head.append(_fit(item.label, room), style=_name_style(item, selected=selected))
        if rounds:
            head.append(rounds, style=TEXT_MUTED)

        meta = Text(_NAME_INDENT if number else "")
        meta.append_text(_status_text(shown))
        spent = _tokens_text(_spent([item]))

        output = card.edge(top=True)
        output.append_text(card.row(head, clock, fill))
        output.append_text(card.row(meta, spent, fill, keep_right=True))
        output.append_text(card.edge(top=False))
        if connector:
            output.append_text(_connector(lit=item.status in SETTLED))
        return output

    @staticmethod
    def _task_label(item: PhaseItem) -> str:
        _base, _sep, task_id = item.id.partition(":")
        if not task_id or item.label == task_id or item.label.startswith(f"{task_id} "):
            return item.label or task_id
        return f"{task_id} · {item.label}"
