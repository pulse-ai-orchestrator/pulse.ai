"""The run's status, total time and progress, as the cockpit header shows them."""

from __future__ import annotations

import asyncio

import pytest
from rich.style import Style
from textual.app import App, ComposeResult
from textual.widgets import Static

from pulse.domain.control import RUN_BLOCKED, RUN_STOPPED
from pulse.domain.run import RunStatus
from pulse.history.events import PhaseItem
from pulse.history.status_labels import status_color
from pulse.tui.palette import BG, DONE_FILL, INK_LIGHT, RAISED, TEXT_DIM
from pulse.tui.state import CockpitState, PhaseStatus
from pulse.tui.theme import COCKPIT_CSS
from pulse.tui.widgets.app_header import AppHeader, format_clock
from pulse.tui.widgets.step_hero import segment_meter, step_meter

STEPS = [("one", "Um"), ("two", "Dois"), ("three", "Três")]


def _state(*statuses: PhaseStatus) -> CockpitState:
    state = CockpitState()
    state.configure_workflow("demo", label="Demo", steps=STEPS[: len(statuses)])
    for phase, status in zip(state.phases, statuses, strict=True):
        phase.status = status
    return state


def _closed(seconds: float, *, waited: float = 0.0) -> PhaseItem:
    return PhaseItem(
        id="x",
        label="x",
        status=PhaseStatus.DONE,
        started_at=100.0,
        ended_at=100.0 + seconds,
        waiting_total=waited,
    )


def test_a_question_outranks_every_other_run_status():
    """The user is the bottleneck: the header must say so even while a step runs."""
    state = _state(PhaseStatus.DONE, PhaseStatus.RUNNING)
    state.phases[1].begin_waiting(now=10.0)

    assert state.run_status() is RunStatus.AWAITING_INPUT


@pytest.mark.parametrize(
    ("statuses", "exit_code", "expected"),
    [
        ((PhaseStatus.DONE, PhaseStatus.RUNNING), None, RunStatus.RUNNING),
        ((PhaseStatus.DONE, PhaseStatus.DONE), 0, RunStatus.COMPLETED),
        ((PhaseStatus.DONE, PhaseStatus.SKIPPED), None, RunStatus.COMPLETED),
        ((PhaseStatus.DONE, PhaseStatus.FAILED), None, RunStatus.FAILED),
        ((PhaseStatus.DONE, PhaseStatus.PENDING), 1, RunStatus.FAILED),
        ((PhaseStatus.BLOCKED, PhaseStatus.PENDING), None, RunStatus.BLOCKED),
        ((PhaseStatus.DONE, PhaseStatus.PENDING), RUN_BLOCKED, RunStatus.BLOCKED),
        ((PhaseStatus.DONE, PhaseStatus.PENDING), None, RunStatus.PENDING),
    ],
)
def test_the_run_status_is_read_from_the_steps_and_the_exit_code(
    statuses: tuple[PhaseStatus, ...], exit_code: int | None, expected: RunStatus
):
    """A run reopened from history has no exit code, so the steps alone must name it."""
    state = _state(*statuses)
    state.exit_code = exit_code

    assert state.run_status() is expected


def test_a_stopped_run_says_stopped_not_failed():
    state = _state(PhaseStatus.DONE, PhaseStatus.RUNNING)
    state.mark_finished(RUN_STOPPED)

    assert state.run_status() is RunStatus.STOPPED


def test_a_run_with_no_steps_is_pending_not_completed():
    """Zero of zero steps is not a delivery."""
    assert CockpitState().run_status() is RunStatus.PENDING


def test_the_run_total_sums_each_step_net_of_waiting_on_the_user():
    state = CockpitState()
    state.phases = [
        _closed(90.0, waited=30.0),
        _closed(45.0),
        PhaseItem(id="later", label="later"),
    ]

    assert state.elapsed_seconds() == pytest.approx(105.0)


def test_a_step_that_never_started_has_no_clock():
    assert PhaseItem(id="x", label="x").elapsed_seconds(now=500.0) is None


def test_the_total_clock_keeps_one_width_past_the_hour():
    assert format_clock(0) == "00:00:00"
    assert format_clock(36 * 60 + 17) == "00:36:17"
    assert format_clock(10 * 3600 + 5) == "10:00:05"
    assert format_clock(-3) == "00:00:00"


def test_the_segment_meter_lights_settled_steps_and_paints_the_live_one():
    """Settled steps share one light; only the live step carries its status color."""
    phases = [
        PhaseItem(id="a", label="a", status=PhaseStatus.DONE),
        PhaseItem(id="b", label="b", status=PhaseStatus.RUNNING),
        PhaseItem(id="c", label="c", status=PhaseStatus.PENDING),
    ]

    meter = segment_meter(phases, cells=6)

    assert meter.plain == "▮ " * 6
    tones = [str(span.style) for span in meter.spans]
    assert tones[0] == tones[1], "a step owns two cells of six"
    assert tones[2] == tones[3] == status_color("running")
    assert len({tones[0], tones[2], tones[4]}) == 3


def test_a_fan_out_wider_than_the_meter_is_sampled_not_overflowed():
    phases = [PhaseItem(id=f"t{n}", label="t", status=PhaseStatus.DONE) for n in range(40)]

    assert segment_meter(phases, cells=24).plain == "▮ " * 24


def _meter_state(*phases: PhaseItem) -> CockpitState:
    state = CockpitState()
    state.phases = list(phases)
    state.base_labels = {"run": "Implementar"}
    return state


def test_the_step_meter_numbers_each_step_and_names_now_and_next():
    """One numbered block per step, a fan-out counting once; the caption names the
    live step and the next one to run."""
    state = _meter_state(
        PhaseItem(id="plan", label="Planejar", status=PhaseStatus.DONE),
        PhaseItem(id="run:T1", label="Um", status=PhaseStatus.DONE),
        PhaseItem(id="run:T2", label="Dois", status=PhaseStatus.RUNNING),
        PhaseItem(id="review", label="Revisar", status=PhaseStatus.PENDING),
    )

    faces, caption = step_meter(state, width=40).plain.splitlines()

    assert len(faces) == 40
    assert faces.split() == ["✓", "1", "●", "2", "3"], "pending shows only its number"
    assert caption.startswith("AGORA · IMPLEMENTAR")
    assert caption.endswith("A SEGUIR · REVISAR")


@pytest.mark.parametrize(
    ("status", "awaiting", "icon", "fill", "ink"),
    [
        (PhaseStatus.DONE, False, "✓", DONE_FILL, INK_LIGHT),
        (PhaseStatus.RUNNING, False, "●", status_color("running"), BG),
        (PhaseStatus.RUNNING, True, "◆", status_color("awaiting_input"), BG),
        (PhaseStatus.FAILED, False, "✗", status_color("failed"), INK_LIGHT),
        (PhaseStatus.BLOCKED, False, "⊘", status_color("blocked"), BG),
        (PhaseStatus.SKIPPED, False, "↷", RAISED, status_color("skipped")),
        (PhaseStatus.PENDING, False, "", RAISED, TEXT_DIM),
    ],
)
def test_each_state_paints_its_block_and_marks_it_with_its_icon(
    status: PhaseStatus, awaiting: bool, icon: str, fill: str, ink: str
):
    """Done is green with white ink; every other state is told apart by color and icon."""
    step = PhaseItem(id="b", label="B", status=status)
    if awaiting:
        step.begin_waiting(now=1.0)
    other = PhaseItem(id="a", label="A", status=PhaseStatus.PENDING)
    state = _meter_state(other, step)
    state.selected_phase_index = 0

    meter = step_meter(state, width=20)
    faces = meter.plain.splitlines()[0]
    # Twenty cells, two blocks: the first takes ten, a gap, then the step's nine.
    block = faces[11:]
    style = next(
        Style.parse(str(span.style)) for span in meter.spans if span.start <= 11 < span.end
    )

    assert "2" in block
    if icon:
        assert icon in block
    assert style.bgcolor == Style.parse(f"on {fill}").bgcolor
    assert style.color == Style.parse(ink).color


def test_a_finished_run_says_so_and_too_many_steps_fall_back_to_segments():
    done = [PhaseItem(id=f"s{n}", label="s", status=PhaseStatus.DONE) for n in range(3)]
    many = [PhaseItem(id=f"s{n}", label="s", status=PhaseStatus.PENDING) for n in range(30)]

    assert step_meter(_meter_state(*done), width=30).plain.splitlines()[-1] == (
        "TODAS AS ETAPAS CONCLUÍDAS"
    )
    narrow = step_meter(_meter_state(*many), width=40).plain.splitlines()
    assert narrow[0] == "▮ " * 20
    assert narrow[1].startswith("0 DE 30 CONCLUÍDAS")


def test_the_header_names_the_run_and_shows_its_light_and_total():
    state = _state(PhaseStatus.DONE, PhaseStatus.RUNNING, PhaseStatus.PENDING)
    state.phases[0].started_at, state.phases[0].ended_at = 0.0, 125.0
    state.phases[1].started_at = 10.0
    state.phases[1].begin_waiting(now=70.0)
    state.set_branch("pulse/demo")
    state.set_model("opus")

    async def run() -> dict[str, str]:
        class Harness(App[None]):
            CSS = COCKPIT_CSS

            def compose(self) -> ComposeResult:
                yield AppHeader()

        app = Harness()
        async with app.run_test(size=(140, 10)) as pilot:
            app.query_one(AppHeader).sync_from_state(state)
            await pilot.pause()
            return {
                key: str(app.query_one(f"#{key}", Static).render())
                for key in ("run-identity", "run-signal")
            }

    shown = asyncio.run(run())

    assert shown["run-identity"] == "■ PULSE  │ Fluxo DEMO  │ Branch  pulse/demo   │ Modelo opus"
    assert shown["run-signal"] == (
        " ● PRECISA DE VOCÊ   Progresso 1/3 etapas (33%)   TOTAL 00:03:05 "
    )


def test_a_narrow_header_drops_field_names_before_it_drops_the_branch():
    """Status, progress and branch outrank the field names when columns run out."""
    state = _state(PhaseStatus.DONE, PhaseStatus.RUNNING, PhaseStatus.PENDING)
    state.set_branch("pulse/demo")
    state.set_model("opus")

    async def run() -> dict[str, str]:
        class Harness(App[None]):
            CSS = COCKPIT_CSS

            def compose(self) -> ComposeResult:
                yield AppHeader()

        app = Harness()
        async with app.run_test(size=(90, 10)) as pilot:
            app.query_one(AppHeader).sync_from_state(state)
            await pilot.pause()
            return {
                key: str(app.query_one(f"#{key}", Static).render())
                for key in ("run-identity", "run-signal")
            }

    shown = asyncio.run(run())

    assert "Fluxo" not in shown["run-identity"]
    assert "pulse/demo" in shown["run-identity"]
    assert shown["run-signal"] == " ● EXECUTANDO   1/3 etapas   TOTAL 00:00:00 "
