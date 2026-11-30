"""The selected step at a glance: its name, its light, its clock in large type, the run's shape."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widget import Widget
from textual.widgets import Static

from pulse.history.events import PhaseItem, format_tokens
from pulse.history.status_labels import normalize, status_color, status_icon
from pulse.tui import dot_matrix, strings
from pulse.tui.palette import (
    BG,
    DONE_FILL,
    INK_LIGHT,
    LIME,
    RAISED,
    TEXT,
    TEXT_DIM,
    TEXT_MUTED,
)
from pulse.tui.state import (
    SETTLED,
    CockpitState,
    PhaseStatus,
    group_display_status,
    group_status,
)
from pulse.tui.status_led import status_led
from pulse.tui.widgets.app_header import format_clock

if TYPE_CHECKING:
    from typing import Unpack

    from pulse.tui.widgets.options import WidgetOptions

_TICK_SECONDS = 1.0
# Below this many rows for the stream, the large clock would squeeze the log out.
ROOMY_STREAM_ROWS = 32
_SEGMENT = "▮ "
_SEGMENT_DONE = "#BDBDC2"
_SEGMENT_IDLE = "#2E2E32"
_PILL_GAP = 1
# Narrower than this a numbered block cannot hold its number; the meter falls back to segments.
_PILL_MIN = 3
# States that fill their block with their own color.
_LIVE = frozenset({"running", "awaiting_input", "failed", "blocked"})
# (fill, ink) per state: settled in deep green, live in its status color; pending
# and skipped stay unlit. Ink is white where the fill is dark enough for it.
_PILL_TONES: dict[str, tuple[str, str]] = {
    "done": (DONE_FILL, INK_LIGHT),
    "running": (status_color("running"), BG),
    "awaiting_input": (status_color("awaiting_input"), BG),
    "failed": (status_color("failed"), INK_LIGHT),
    "blocked": (status_color("blocked"), BG),
}


def step_number(state: CockpitState, index: int) -> int:
    """The step's position as the sidebar numbers it: a fan-out counts once."""
    for number, (_key, members) in enumerate(state.phase_groups(), start=1):
        if any(member_index == index for member_index, _phase in members):
            return number
    return 0


def clock_tone(phase: PhaseItem, elapsed: str) -> str:
    if not elapsed:
        return TEXT_DIM
    if phase.status in SETTLED:
        return TEXT
    return status_color(phase.display_status())


def segment_meter(phases: list[PhaseItem], cells: int) -> Text:
    """Discrete segments across the run: settled steps lit, the live one in its color.

    Each step owns a share of the cells, so a long fan-out narrows its steps
    instead of overflowing the bar.
    """
    meter = Text()
    count = len(phases)
    if not count or cells <= 0:
        return meter
    for cell in range(cells):
        phase = phases[cell * count // cells]
        if phase.status in SETTLED:
            tone = _SEGMENT_DONE
        elif phase.status == PhaseStatus.PENDING:
            tone = _SEGMENT_IDLE
        else:
            tone = status_color(phase.display_status())
        meter.append(_SEGMENT, style=tone)
    return meter


def _pill_tone(status: PhaseStatus, shown: str, *, selected: bool) -> tuple[str, str]:
    """(fill, ink) of a step's block; every state has its own, so the bar reads at a glance."""
    key = normalize(shown)
    if key in _PILL_TONES:
        fill, ink = _PILL_TONES[key]
        return fill, f"bold {ink}"
    if status == PhaseStatus.SKIPPED:
        return RAISED, f"bold {TEXT}" if selected else status_color("skipped")
    return RAISED, f"bold {TEXT}" if selected else TEXT_DIM


def _pill_face(number: int, shown: str, cells: int) -> str:
    """The block's number, after the state's icon when the block is wide enough for both."""
    key = normalize(shown)
    label = str(number) if key == "pending" else f"{status_icon(shown)} {number}"
    if len(label) > cells:
        label = str(number)
    return label.center(cells)


def _spread(width: int, count: int) -> list[int]:
    """`count` block widths filling `width` with one-cell gaps; the first ones take the slack."""
    cells = width - (count - 1) * _PILL_GAP
    base, extra = divmod(cells, count)
    return [base + (1 if index < extra else 0) for index in range(count)]


def _edges(left: Text, right: Text, width: int) -> Text:
    """`left` and `right` pushed to the edges of `width`; `right` gives way when both do not fit."""
    if left.cell_len + right.cell_len + 1 > width:
        right = Text()
    line = left.copy()
    line.truncate(width, overflow="ellipsis")
    line.append(" " * max(0, width - line.cell_len - right.cell_len))
    line.append_text(right)
    return line


def meter_caption(state: CockpitState, width: int) -> Text:
    """Under the blocks: the step running now and the one that follows it."""
    steps = [
        (
            state.base_step_label(key) or key if key else members[0][1].label,
            [phase for _index, phase in members],
        )
        for key, members in state.phase_groups()
    ]
    if not steps:
        return Text()
    shows = [group_display_status(phases) for _label, phases in steps]
    statuses = [group_status(phases) for _label, phases in steps]
    if all(status in SETTLED for status in statuses):
        return Text(strings.METER_ALL_DONE, style=LIME)
    live = next((n for n, shown in enumerate(shows) if normalize(shown) in _LIVE), None)
    after = 0 if live is None else live + 1
    upcoming = next(
        (n for n in range(after, len(steps)) if statuses[n] == PhaseStatus.PENDING), None
    )
    if live is None:
        done = sum(1 for status in statuses if status in SETTLED)
        left = Text(strings.METER_PROGRESS.format(done=done, total=len(steps)), style=TEXT_MUTED)
    else:
        name = steps[live][0].upper()
        left = Text(strings.METER_NOW.format(name=name), style=status_color(shows[live]))
    if upcoming is not None:
        right = Text(strings.METER_NEXT.format(name=steps[upcoming][0].upper()), style=TEXT_DIM)
    else:
        right = Text(strings.METER_LAST, style=TEXT_DIM)
    return _edges(left, right, width)


def step_meter(state: CockpitState, width: int) -> Text:
    """One numbered block per step (a fan-out counts once), then a caption.

    Too many steps for a number each, and the meter falls back to segments.
    """
    groups = state.phase_groups()
    if not groups or width <= 0:
        return Text()
    widths = _spread(width, len(groups))
    if min(widths) < _PILL_MIN:
        meter = segment_meter(state.phases, width // len(_SEGMENT))
        meter.append("\n")
        meter.append_text(meter_caption(state, width))
        return meter
    faces = Text()
    for number, ((_key, members), cells) in enumerate(zip(groups, widths, strict=True), start=1):
        phases = [phase for _index, phase in members]
        shown = group_display_status(phases)
        selected = any(index == state.selected_phase_index for index, _phase in members)
        fill, ink = _pill_tone(group_status(phases), shown, selected=selected)
        if number > 1:
            faces.append(" " * _PILL_GAP)
        underline = " underline" if selected else ""
        faces.append(_pill_face(number, shown, cells), style=f"{ink}{underline} on {fill}")
    return Text("\n").join([faces, meter_caption(state, width)])


def big_clock(label: str, tone: str, room: int) -> Text:
    """`label` in dot-matrix when it fits in `room` cells, else in plain bold."""
    if not dot_matrix.supports(label) or dot_matrix.width(label) > room:
        return Text(label, style=f"bold {tone}")
    return Text("\n".join(dot_matrix.render(label)), style=tone)


def tile(label: str, value: str, hint: Text | None = None) -> Text:
    text = Text()
    text.append(f"{label}  ", style=TEXT_MUTED)
    text.append(value, style=f"bold {TEXT}")
    if hint is not None:
        text.append("   ")
        text.append_text(hint)
    return text


def open_hint() -> Text:
    """How to open the step's artifacts, where the count already draws the eye."""
    hint = Text()
    hint.append(strings.TILE_ARTIFACTS_KEY, style=LIME)
    hint.append(strings.TILE_ARTIFACTS_HINT, style=TEXT_MUTED)
    return hint


class StepHero(Widget):
    def __init__(self, state: CockpitState, **kwargs: Unpack[WidgetOptions]) -> None:
        super().__init__(**kwargs)
        self._state = state

    def compose(self) -> ComposeResult:
        with Horizontal(id="hero-top"):
            yield Static("", id="hero-label")
            yield Static("", id="hero-led")
        with Horizontal(id="hero-main"):
            yield Static("", id="hero-clock")
            yield Static("", id="hero-aside")
        yield Static("", id="hero-meter")
        with Horizontal(id="hero-tiles"):
            for name in ("steps", "total", "tokens", "artifacts"):
                yield Static("", id=f"tile-{name}", classes="hero-tile")

    def on_mount(self) -> None:
        self.set_interval(_TICK_SECONDS, self.refresh_hero)

    def on_resize(self) -> None:
        self.refresh_hero()

    def sync_from_state(self, state: CockpitState) -> None:
        self._state = state
        self.refresh_hero()

    def refresh_hero(self) -> None:
        state = self._state
        width = self.content_region.width
        self._render_step(state, width if self._roomy() else 0)
        self.query_one("#hero-meter", Static).update(step_meter(state, width))
        done, total = state.done_count(), state.total_count()
        tokens = state.context_total()
        documents = len(state.displayable_artifacts())
        tiles = {
            "steps": tile(strings.TILE_STEPS, f"{done}/{total}" if total else strings.TILE_EMPTY),
            "total": tile(strings.TILE_TOTAL, format_clock(state.elapsed_seconds())),
            "tokens": tile(
                strings.TILE_TOKENS, format_tokens(tokens) if tokens else strings.TILE_EMPTY
            ),
            "artifacts": tile(
                strings.TILE_ARTIFACTS,
                str(documents) if documents else strings.TILE_EMPTY,
                open_hint() if documents and not state.artifact_pane_open else None,
            ),
        }
        for name, content in tiles.items():
            self.query_one(f"#tile-{name}", Static).update(content)

    def _roomy(self) -> bool:
        parent = self.parent
        if not isinstance(parent, Widget):
            return True
        if parent.has_class("-asking"):
            return False
        height = parent.size.height
        return height == 0 or height >= ROOMY_STREAM_ROWS

    def _render_step(self, state: CockpitState, room: int) -> None:
        label = self.query_one("#hero-label", Static)
        led = self.query_one("#hero-led", Static)
        clock = self.query_one("#hero-clock", Static)
        aside = self.query_one("#hero-aside", Static)
        phase = state.selected_nav_item()
        if phase is None:
            label.update(Text(strings.HERO_NO_STEP, style=TEXT_MUTED))
            led.update("")
            clock.update(big_clock(strings.HERO_IDLE_CLOCK, TEXT_DIM, room))
            aside.update("")
            return
        number = step_number(state, state.selected_phase_index)
        name = strings.HERO_LABEL.format(number=number, name=phase.label.upper())
        label.update(Text(name, style=TEXT_MUTED))
        led.update(status_led(phase.display_status()))
        elapsed = phase.elapsed_label()
        reading = big_clock(elapsed or strings.HERO_IDLE_CLOCK, clock_tone(phase, elapsed), room)
        clock.update(reading)
        # Sit the caption on the clock's baseline, as a unit beside a reading.
        rows = len(reading.plain.splitlines())
        aside.update(Text("\n" * (rows - 1) + strings.HERO_STEP_TIME, style=TEXT_MUTED))
