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

from pulse.history.status_labels import status_color, status_label
from pulse.tui import strings
from pulse.tui.palette import LIME, RAISED, TEXT, TEXT_DIM, TEXT_MUTED
from pulse.tui.state import NAV_PHASE, CockpitState, PhaseItem, PhaseStatus

if TYPE_CHECKING:
    from typing import Unpack

    from pulse.tui.widgets.options import WidgetOptions


class NavSelected(Message):
    def __init__(self, kind: str, index: int) -> None:
        super().__init__()
        self.kind = kind
        self.index = index


PhaseSelected = NavSelected

_SETTLED = frozenset({PhaseStatus.DONE, PhaseStatus.SKIPPED})
# Before the first layout the widget has no width; render for the narrowest sidebar.
_FALLBACK_WIDTH = 28
_NO_CLOCK = "–"
_CONNECTOR = "┊"


def _row(left: Text, right: Text, width: int, background: str) -> Text:
    """`left` and `right` pushed to the edges of one line, painted on `background`."""
    row = Text()
    row.append_text(left)
    row.append(" " * max(1, width - left.cell_len - right.cell_len))
    row.append_text(right)
    if background:
        row.stylize(f"on {background}")
    row.append("\n")
    return row


def _fit(label: str, room: int) -> str:
    room = max(4, room)
    return label if len(label) <= room else f"{label[: room - 1]}…"


def _status_text(status: str) -> Text:
    """The status in words: quiet when settled or waiting its turn, colored when it is live."""
    quiet = status in {PhaseStatus.DONE.value, PhaseStatus.SKIPPED.value, "pending"}
    return Text(status_label(status), style=TEXT_DIM if quiet else status_color(status))


def _number_style(status: PhaseStatus, shown: str) -> str:
    if status in _SETTLED:
        return LIME
    if status == PhaseStatus.PENDING:
        return TEXT_DIM
    return f"bold {status_color(shown)}"


def _clock_style(item: PhaseItem, shown: str, ticking: bool) -> str:
    if not ticking:
        return TEXT_DIM
    if item.status in _SETTLED:
        return TEXT_MUTED
    return f"bold {status_color(shown)}"


def _name_style(item: PhaseItem, *, selected: bool) -> str:
    if selected:
        return f"bold {TEXT}"
    if item.status == PhaseStatus.PENDING:
        return TEXT_MUTED
    return TEXT


def _group_status(statuses: list[PhaseStatus]) -> PhaseStatus:
    """The fan-out's status: the most urgent of its tasks."""
    for urgent in (PhaseStatus.FAILED, PhaseStatus.BLOCKED, PhaseStatus.RUNNING):
        if urgent in statuses:
            return urgent
    if all(status in _SETTLED for status in statuses):
        return PhaseStatus.DONE
    return PhaseStatus.PENDING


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
            if key:
                output.append_text(self._render_group(state, key, members, number=number))
                line += 2
            for position, (index, phase) in enumerate(members):
                last = number == len(groups) and position == len(members) - 1
                self._slots.append((line, line + 2, NAV_PHASE, index))
                output.append_text(
                    self._render_item(
                        state,
                        phase,
                        selected=index == state.selected_phase_index,
                        now=now,
                        nested=bool(key),
                        number=0 if key else number,
                        connector=not last,
                    )
                )
                line += 3
        return output

    def _render_group(
        self,
        state: CockpitState,
        key: str,
        members: list[tuple[int, PhaseItem]],
        *,
        number: int,
    ) -> Text:
        """Fan-out header: the step, its most urgent task status and how many settled."""
        statuses = [phase.status for _index, phase in members]
        done = sum(1 for status in statuses if status in _SETTLED)
        status = _group_status(statuses)
        shown = (
            "awaiting_input"
            if any(phase.awaiting_since is not None for _index, phase in members)
            else status.value
        )
        width = self._width()
        head = Text(" ")
        head.append(f"{number:02d}  ", style=_number_style(status, shown))
        count = Text(f"{done}/{len(members)}", style=f"bold {TEXT}")
        room = width - head.cell_len - count.cell_len - 1
        head.append(_fit(state.base_step_label(key) or key, room), style=f"bold {TEXT}")
        output = _row(head, count, width, "")
        output.append_text(_row(Text("     ").append_text(_status_text(shown)), Text(), width, ""))
        return output

    def _render_item(
        self,
        state: CockpitState,
        item: PhaseItem,
        *,
        selected: bool,
        now: float,
        nested: bool = False,
        number: int = 0,
        connector: bool = True,
    ) -> Text:
        """Name and clock, then the status in words, then the dotted link to the next step."""
        shown = item.display_status()
        focused = selected and state.focus_target == "phases"
        width = self._width()
        background = RAISED if selected else ""
        indent = "     " if nested else ""

        head = Text("▎" if focused else " ", style=LIME)
        head.append(indent)
        if number:
            head.append(f"{number:02d}  ", style=_number_style(item.status, shown))
        lead = head.cell_len

        elapsed = item.elapsed_label(now)
        clock = Text(elapsed or _NO_CLOCK, style=_clock_style(item, shown, bool(elapsed)))
        rounds = f" ×{item.rounds}" if item.rounds > 1 else ""
        room = width - lead - clock.cell_len - len(rounds) - 1
        head.append(
            _fit(self._item_label(item, nested=nested), room),
            style=_name_style(item, selected=selected),
        )
        if rounds:
            head.append(rounds, style=TEXT_MUTED)
        output = _row(head, clock, width, background)

        meta = Text(" " * lead)
        meta.append_text(_status_text(shown))
        context = Text(state.context_label(item), style=TEXT_DIM)
        output.append_text(_row(meta, context, width, background))

        link = Text(" " * (len(indent) + 2))
        if connector:
            link.append(_CONNECTOR, style=LIME if item.status in _SETTLED else TEXT_DIM)
        output.append_text(link)
        output.append("\n")
        return output

    @staticmethod
    def _item_label(item: PhaseItem, *, nested: bool) -> str:
        if not nested:
            return item.label
        _base, _sep, task_id = item.id.partition(":")
        if not task_id or item.label == task_id or item.label.startswith(f"{task_id} "):
            return item.label or task_id
        return f"{task_id} · {item.label}"
