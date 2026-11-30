"""The selected step at a glance: its name, its light, its clock in large type, the run's shape."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widget import Widget
from textual.widgets import Static

from pulse.history.events import PhaseItem, format_tokens
from pulse.history.status_labels import status_color
from pulse.tui import dot_matrix, strings
from pulse.tui.palette import LIME, TEXT, TEXT_DIM, TEXT_MUTED
from pulse.tui.state import CockpitState, PhaseStatus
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
_SETTLED = frozenset({PhaseStatus.DONE, PhaseStatus.SKIPPED})


def step_number(state: CockpitState, index: int) -> int:
    """The step's position as the sidebar numbers it: a fan-out counts once."""
    for number, (_key, members) in enumerate(state.phase_groups(), start=1):
        if any(member_index == index for member_index, _phase in members):
            return number
    return 0


def clock_tone(phase: PhaseItem, elapsed: str) -> str:
    if not elapsed:
        return TEXT_DIM
    if phase.status in _SETTLED:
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
        if phase.status in _SETTLED:
            tone = _SEGMENT_DONE
        elif phase.status == PhaseStatus.PENDING:
            tone = _SEGMENT_IDLE
        else:
            tone = status_color(phase.display_status())
        meter.append(_SEGMENT, style=tone)
    return meter


def big_clock(label: str, tone: str, room: int) -> Text:
    """`label` in dot-matrix when it fits in `room` cells, else in plain bold."""
    if not dot_matrix.supports(label) or dot_matrix.width(label) > room:
        return Text(label, style=f"bold {tone}")
    return Text("\n".join(dot_matrix.render(label)), style=tone)


def tile(label: str, value: str, hint: Text | None = None) -> Text:
    text = Text()
    text.append(f"{label}\n", style=TEXT_MUTED)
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
        self.query_one("#hero-meter", Static).update(
            segment_meter(state.phases, width // len(_SEGMENT))
        )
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
