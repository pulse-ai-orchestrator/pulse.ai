"""Answer options as cards: a letter key, the label, and the card's state at a glance."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Static

from pulse.tui import strings

if TYPE_CHECKING:
    from typing import Unpack

    from pulse.tui.widgets.options import WidgetOptions

# Card chrome around a label: border (2), padding (2), key chip (3) and its gap (2).
_CARD_CHROME = 9
_HINT_WIDTH = 8
_CARD_BORDER_ROWS = 2
_GRID_GUTTER = 1
_MAX_COLUMNS = 2


def split_label(label: str) -> tuple[str, str]:
    """`"A) Pequena"` → `("A", "Pequena")`; a label with no `X)` prefix has no key."""
    head, separator, rest = label.strip().partition(")")
    head = head.strip()
    if separator and len(head) == 1 and head.isalnum():
        return head.upper(), rest.strip()
    return "", label.strip()


def choice_hotkeys(choices: list[tuple[str, str]]) -> dict[str, int]:
    """Key → option index, read from the letter each card shows."""
    keys: dict[str, int] = {}
    for index, (_option_id, label) in enumerate(choices):
        key = split_label(label)[0].lower()
        if key and key not in keys:
            keys[key] = index
    return keys


def grid_columns(labels: list[str], width: int) -> int:
    """Two columns when every label fits on one line of a half-width card, else one."""
    if len(labels) < _MAX_COLUMNS:
        return 1
    half = (width - _GRID_GUTTER) // _MAX_COLUMNS - _CARD_CHROME - _HINT_WIDTH
    fits = all(len(split_label(label)[1]) <= half for label in labels)
    return _MAX_COLUMNS if fits else 1


def grid_height(labels: list[str], width: int, *, dense: bool = False) -> int:
    """Rows the grid needs at `width`, wrapped labels included; `dense` drops card borders."""
    columns = grid_columns(labels, width)
    room = max(8, (width - _GRID_GUTTER * (columns - 1)) // columns - _CARD_CHROME - _HINT_WIDTH)
    border = 0 if dense else _CARD_BORDER_ROWS
    heights = [border + max(1, math.ceil(len(split_label(label)[1]) / room)) for label in labels]
    return sum(max(heights[start : start + columns]) for start in range(0, len(heights), columns))


class ChoiceGrid(Widget, can_focus=True):
    """Pick one option, or mark several, by arrow, by letter or by click.

    `multiple` turns the cards into checkboxes: a letter or space marks, Enter
    sends what is marked. `dense` drops the card borders so a long list still
    fits a short terminal.
    """

    BINDINGS = [
        Binding("up", "move(-1, 'row')", show=False),
        Binding("down", "move(1, 'row')", show=False),
        Binding("left", "move(-1, 'cell')", show=False),
        Binding("right", "move(1, 'cell')", show=False),
        Binding("enter", "confirm", show=False),
        Binding("space", "mark", show=False),
    ]

    highlighted: reactive[int] = reactive(0)

    class Picked(Message):
        def __init__(self, option_id: str) -> None:
            super().__init__()
            self.option_id = option_id

    class Submitted(Message):
        def __init__(self, option_ids: list[str]) -> None:
            super().__init__()
            self.option_ids = option_ids

    def __init__(
        self,
        choices: list[tuple[str, str]],
        *,
        multiple: bool = False,
        dense: bool = False,
        start: int = 0,
        **kwargs: Unpack[WidgetOptions],
    ) -> None:
        super().__init__(**kwargs)
        self._choices = choices
        self._multiple = multiple
        self._marked: set[int] = set()
        self._columns = 1
        self.set_reactive(ChoiceGrid.highlighted, max(0, min(start, len(choices) - 1)))
        self.set_class(multiple, "-multiple")
        self.set_class(dense, "-dense")

    def compose(self) -> ComposeResult:
        hint = strings.CHOICE_MARKED if self._multiple else strings.CHOICE_ENTER
        for index, (_option_id, label) in enumerate(self._choices):
            key, text = split_label(label)
            with Horizontal(classes="choice", id=f"choice-{index}"):
                yield Static(key or "·", classes="choice-key")
                yield Static(text, classes="choice-label")
                yield Static(hint, classes="choice-hint")

    def on_mount(self) -> None:
        self._paint()

    def on_resize(self) -> None:
        labels = [label for _option_id, label in self._choices]
        columns = grid_columns(labels, self.size.width)
        if columns != self._columns:
            self._columns = columns
            self.styles.grid_size_columns = columns

    @property
    def marked_ids(self) -> list[str]:
        return [self._choices[index][0] for index in sorted(self._marked)]

    def watch_highlighted(self) -> None:
        self._paint()

    def action_move(self, delta: int, unit: str) -> None:
        step = self._columns if unit == "row" else 1
        target = self.highlighted + delta * step
        if 0 <= target < len(self._choices):
            self.highlighted = target

    def action_confirm(self) -> None:
        if self._multiple:
            self.post_message(self.Submitted(self.marked_ids))
            return
        self.post_message(self.Picked(self._choices[self.highlighted][0]))

    def action_mark(self) -> None:
        if self._multiple:
            self._toggle(self.highlighted)

    def on_key(self, event: events.Key) -> None:
        index = choice_hotkeys(self._choices).get(event.key.lower())
        if index is None:
            return
        event.stop()
        event.prevent_default()
        self.highlighted = index
        if self._multiple:
            self._toggle(index)
            return
        self.post_message(self.Picked(self._choices[index][0]))

    def on_click(self, event: events.Click) -> None:
        for index in range(len(self._choices)):
            card = self.query_one(f"#choice-{index}", Horizontal)
            if not card.region.contains(event.screen_x, event.screen_y):
                continue
            event.stop()
            self.focus()
            self.highlighted = index
            if self._multiple:
                self._toggle(index)
            else:
                self.post_message(self.Picked(self._choices[index][0]))
            return

    def _toggle(self, index: int) -> None:
        self._marked.symmetric_difference_update({index})
        self._paint()

    def _paint(self) -> None:
        # The highlight watcher can fire before `compose` has built the cards.
        cards = list(self.query(".choice").results(Horizontal))
        for index, card in enumerate(cards):
            card.set_class(index == self.highlighted, "-highlighted")
            card.set_class(index in self._marked, "-marked")
        if 0 <= self.highlighted < len(cards):
            cards[self.highlighted].scroll_visible(animate=False)
