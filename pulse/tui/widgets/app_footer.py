from __future__ import annotations

from typing import TYPE_CHECKING

from rich.text import Text
from textual.app import ComposeResult
from textual.widget import Widget
from textual.widgets import Static

from pulse.tui import strings
from pulse.tui.palette import LIME, RAISED, TEXT, TEXT_DIM, TEXT_MUTED
from pulse.tui.state import CockpitState

if TYPE_CHECKING:
    from typing import Unpack

    from pulse.tui.widgets.options import WidgetOptions

_KEY_SEPARATOR = "  ·  "


def keycap(key: str) -> Text:
    """A key as a small raised cap, so shortcuts read as keys and not as words."""
    return Text(f" {key} ", style=f"bold {TEXT} on {RAISED}")


def key_hints(keys: list[tuple[str, str]]) -> Text:
    hints = Text()
    for index, (key, label) in enumerate(keys):
        if index:
            hints.append(_KEY_SEPARATOR, style=TEXT_DIM)
        hints.append_text(keycap(key))
        hints.append(f" {label}", style=TEXT_MUTED)
    return hints


def focus_hint(focus: str) -> Text:
    hint = Text()
    hint.append(f"{strings.FOOTER_FOCUS} ", style=TEXT_DIM)
    hint.append("● ", style=LIME)
    hint.append(focus, style=TEXT)
    return hint


class AppFooter(Widget):
    def __init__(
        self, back_label: str = strings.FOOTER_MENU, **kwargs: Unpack[WidgetOptions]
    ) -> None:
        super().__init__(**kwargs)
        self._back_label = back_label

    def compose(self) -> ComposeResult:
        yield Static(id="footer-keys")
        yield Static(id="footer-focus")

    def on_mount(self) -> None:
        self.sync_from_state(None)

    def sync_from_state(self, state: CockpitState | None) -> None:
        focus = strings.FOOTER_FOCUS_PHASES
        if state is not None:
            if state.focus_target == "stream":
                focus = strings.FOOTER_FOCUS_STREAM
            elif state.focus_target == "artifact":
                focus = strings.FOOTER_FOCUS_ARTIFACT
        keys: list[tuple[str, str]] = [("↑↓", strings.FOOTER_NAV), ("Tab", strings.FOOTER_FOCUS)]
        if state is not None and state.artifact_pane_open:
            keys += [("A", strings.FOOTER_CLOSE), ("[ ]", strings.FOOTER_FILE)]
        elif state is not None and state.phase_has_artifacts():
            keys.append(("A", strings.FOOTER_OPEN))
        if state is not None and state.running and state.can_stop:
            keys.append(("S", strings.FOOTER_STOP))
        keys.append(("Q", self._back_label))
        self.query_one("#footer-keys", Static).update(key_hints(keys))
        self.query_one("#footer-focus", Static).update(focus_hint(focus))
