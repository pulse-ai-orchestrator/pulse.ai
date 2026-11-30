from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

from rich.text import Text
from textual.app import ComposeResult
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import Static

from pulse.tui import strings
from pulse.tui.palette import TEXT, TEXT_DIM, TEXT_MUTED
from pulse.tui.state import CockpitState
from pulse.tui.status_led import status_led

if TYPE_CHECKING:
    from typing import Unpack

    from pulse.tui.widgets.options import WidgetOptions

_CLOCK_TICK_SECONDS = 1.0
_SEPARATOR = "  ·  "


def format_clock(seconds: float) -> str:
    """`HH:MM:SS`, so the run total keeps one width as it grows."""
    total = int(max(0.0, seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def run_identity(state: CockpitState) -> Text:
    """Who is running what, where: workflow, branch and model, quietly."""
    identity = Text()
    identity.append(strings.HEADER_BRAND, style=f"bold {TEXT}")
    for part in (state.workflow_label, state.branch_label, state.model_label or state.agent_label):
        if part:
            identity.append(_SEPARATOR, style=TEXT_DIM)
            identity.append(part, style=TEXT_MUTED)
    return identity


def run_signal(state: CockpitState) -> Text:
    """The run's light and its total clock, pinned to the right edge."""
    signal = status_led(state.run_status())
    signal.append(_SEPARATOR, style=TEXT_DIM)
    signal.append(f"{strings.HEADER_TOTAL} ", style=TEXT_MUTED)
    signal.append(format_clock(state.elapsed_seconds()), style=f"bold {TEXT}")
    return signal


class AppHeader(Widget):
    def __init__(self, **kwargs: Unpack[WidgetOptions]) -> None:
        super().__init__(**kwargs)
        self._state: CockpitState | None = None

    def compose(self) -> ComposeResult:
        yield Static("", id="run-identity", classes="run-identity")
        yield Static("", id="run-signal", classes="run-signal")

    def on_mount(self) -> None:
        self.set_interval(_CLOCK_TICK_SECONDS, self._tick)

    def sync_from_state(self, state: CockpitState) -> None:
        self._state = state
        self.query_one("#run-identity", Static).update(run_identity(state))
        self._tick()

    def _tick(self) -> None:
        """The clock moves on its own: the screen only syncs when the run reports something."""
        if self._state is None:
            return
        with contextlib.suppress(NoMatches):
            self.query_one("#run-signal", Static).update(run_signal(self._state))
