from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

from rich.text import Text
from textual.app import ComposeResult
from textual.color import Color
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import Static

from pulse.history.status_labels import status_color, status_label
from pulse.tui import strings
from pulse.tui.palette import BG, LIME, RAISED, TEXT, TEXT_DIM, TEXT_MUTED
from pulse.tui.state import CockpitState

if TYPE_CHECKING:
    from typing import Unpack

    from pulse.tui.widgets.options import WidgetOptions

_CLOCK_TICK_SECONDS = 1.0
_DIVIDER = "  │ "
_CHIP_GAP = " "
# How much of a status color shows through its chip: enough to read as that
# state at a glance, little enough that the label on top keeps its contrast.
_CHIP_TINT = 0.18


def format_clock(seconds: float) -> str:
    """`HH:MM:SS`, so the run total keeps one width as it grows."""
    total = int(max(0.0, seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def tint(color: str, amount: float = _CHIP_TINT) -> str:
    """`color` faded into the background, for a chip that carries a state's hue."""
    return Color.parse(BG).blend(Color.parse(color), amount).hex


def _part(identity: Text, label: str, value: str, *, labeled: bool, chip: bool = False) -> None:
    identity.append(_DIVIDER, style=TEXT_DIM)
    if labeled:
        identity.append(f"{label} ", style=TEXT_DIM)
    if chip:
        identity.append(f" {value} ", style=f"{LIME} on {tint(LIME)}")
    else:
        identity.append(value, style=TEXT)


def run_identity(state: CockpitState, *, labeled: bool = True) -> Text:
    """Who is running what, where: brand mark, then workflow, branch and model.

    `labeled=False` drops the field names, for terminals too narrow to spend
    columns on them; the branch keeps its chip so it still reads as a branch.
    """
    identity = Text()
    identity.append(f"{strings.HEADER_MARK} ", style=LIME)
    identity.append(strings.HEADER_BRAND, style=f"bold {TEXT}")
    if state.workflow_label:
        _part(identity, strings.HEADER_WORKFLOW, state.workflow_label, labeled=labeled)
    if state.branch_label:
        _part(identity, strings.HEADER_BRANCH, state.branch_label, labeled=labeled, chip=True)
    if state.model_label:
        _part(identity, strings.HEADER_MODEL, state.model_label, labeled=labeled)
    elif state.agent_label:
        _part(identity, strings.HEADER_AGENT, state.agent_label, labeled=labeled)
    return identity


def status_chip(state: CockpitState) -> Text:
    """The run's state as a chip in its own color: the one thing to read first."""
    status = state.run_status()
    color = status_color(status)
    return Text(f" ● {status_label(status).upper()} ", style=f"bold {color} on {tint(color)}")


def progress_chip(state: CockpitState, *, compact: bool = False) -> Text:
    """How far the run is: steps done over steps planned, and the percentage when there is room."""
    done, total = state.done_count(), state.total_count()
    chip = Text(style=f"on {RAISED}")
    if not compact:
        chip.append(f" {strings.HEADER_PROGRESS}", style=TEXT_MUTED)
    chip.append(f" {done}/{total}", style=f"bold {TEXT}")
    chip.append(f" {strings.HEADER_PROGRESS_UNIT} ", style=TEXT)
    if not compact:
        percent = round(100 * done / total) if total else 0
        chip.append(f"({percent}%) ", style=TEXT_MUTED)
    return chip


def total_chip(state: CockpitState) -> Text:
    chip = Text(style=f"on {RAISED}")
    chip.append(f" {strings.HEADER_TOTAL} ", style=TEXT_MUTED)
    chip.append(f"{format_clock(state.elapsed_seconds())} ", style=f"bold {TEXT}")
    return chip


def run_signal(state: CockpitState, *, compact: bool = False) -> Text:
    """Status, progress and total clock as a row of chips pinned to the right edge."""
    chips = [status_chip(state)]
    if state.total_count():
        chips.append(progress_chip(state, compact=compact))
    chips.append(total_chip(state))
    return Text(_CHIP_GAP).join(chips)


class AppHeader(Widget):
    def __init__(self, **kwargs: Unpack[WidgetOptions]) -> None:
        super().__init__(**kwargs)
        self._state: CockpitState | None = None

    def compose(self) -> ComposeResult:
        yield Static("", id="run-identity", classes="run-identity")
        yield Static("", id="run-signal", classes="run-signal")

    def on_mount(self) -> None:
        self.set_interval(_CLOCK_TICK_SECONDS, self._tick)

    def on_resize(self) -> None:
        self._tick()

    def sync_from_state(self, state: CockpitState) -> None:
        self._state = state
        self._tick()

    def _tick(self) -> None:
        """The clock moves on its own: the screen only syncs when the run reports something.

        Each paint also picks the layout: field names and the full progress
        chip while everything fits on one line, the short forms when it does not.
        """
        if self._state is None:
            return
        identity, signal = run_identity(self._state), run_signal(self._state)
        signal_gap = self.query_one("#run-signal", Static).styles.margin.left
        if identity.cell_len + signal_gap + signal.cell_len > self.content_size.width:
            identity = run_identity(self._state, labeled=False)
            signal = run_signal(self._state, compact=True)
        with contextlib.suppress(NoMatches):
            self.query_one("#run-identity", Static).update(identity)
            self.query_one("#run-signal", Static).update(signal)
