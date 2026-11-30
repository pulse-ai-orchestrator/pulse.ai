"""The cockpit's building blocks: large clock, answer cards, status light, log lines."""

from __future__ import annotations

import asyncio
from concurrent.futures import Future

import pytest
from rich.style import Style

from pulse.history.status_labels import status_color
from pulse.tui import dot_matrix
from pulse.tui.adapters.prompt_bridge import PromptKind, PromptRequest
from pulse.tui.palette import TEXT_MUTED
from pulse.tui.state import CockpitState, LogKind
from pulse.tui.status_led import status_led
from pulse.tui.theme import COCKPIT_CSS
from pulse.tui.widgets.choice_grid import (
    choice_hotkeys,
    grid_columns,
    grid_height,
    split_label,
)
from pulse.tui.widgets.log_stream import LogStream, _fit_target
from pulse.tui.widgets.step_hero import big_clock, step_number


def test_dot_matrix_draws_every_clock_character_on_seven_rows():
    rows = dot_matrix.render("07:52")

    assert len(rows) == dot_matrix.GLYPH_ROWS
    assert max(len(row) for row in rows) == dot_matrix.width("07:52")
    assert all(dot_matrix.supports(text) for text in ("00:00", "1h06", "2d03", "--:--"))


def test_the_clock_falls_back_to_plain_text_when_the_large_type_does_not_fit():
    """A narrow panel or an unknown character must still show the reading, never crash."""
    wide = big_clock("07:52", "#ffffff", room=200)
    narrow = big_clock("07:52", "#ffffff", room=10)
    unknown = big_clock("7 min", "#ffffff", room=200)

    assert len(wide.plain.splitlines()) == dot_matrix.GLYPH_ROWS
    assert narrow.plain == "07:52"
    assert unknown.plain == "7 min"


def test_a_card_label_splits_its_key_from_its_text():
    assert split_label("A) Pequena") == ("A", "Pequena")
    assert split_label("  b) Média ") == ("B", "Média")
    assert split_label("Sem letra") == ("", "Sem letra")
    assert split_label("AB) Duas letras") == ("", "AB) Duas letras")


def test_hotkeys_come_only_from_the_letters_on_the_cards():
    choices = [("x", "A) Um"), ("y", "Sem letra"), ("z", "A) Repetida"), ("w", "C) Três")]

    assert choice_hotkeys(choices) == {"a": 0, "c": 3}


def test_short_labels_share_a_row_and_long_ones_get_their_own():
    short = ["A) Sim", "B) Não", "C) Talvez"]
    long = ["A) Mover todos os lançamentos para Sem categoria e manter o histórico", "B) Não"]

    assert grid_columns(short, width=100) == 2
    assert grid_columns(long, width=100) == 1
    assert grid_columns(["A) Só uma"], width=100) == 1


def test_dense_cards_drop_their_borders_from_the_height():
    labels = ["A) Um", "B) Dois", "C) Três", "D) Quatro"]

    assert grid_height(labels, width=100) == 6, "two rows of bordered cards"
    assert grid_height(labels, width=100, dense=True) == 2


def test_the_status_light_lights_the_label_only_when_the_user_is_needed():
    waiting = status_led("awaiting_input")
    running = status_led("running")

    assert waiting.plain == "● PRECISA DE VOCÊ"
    assert running.plain == "● EXECUTANDO"
    label_color = {
        name: Style.parse(str(led.spans[-1].style)).color
        for name, led in (("waiting", waiting), ("running", running))
    }
    assert label_color["waiting"] == Style.parse(status_color("awaiting_input")).color
    assert label_color["running"] == Style.parse(TEXT_MUTED).color


@pytest.mark.parametrize(
    ("kind", "text", "expected"),
    [
        (LogKind.READ, "app/Domain/Categories/Category.php", "…ories/Category.php"),
        (LogKind.SHELL, "php artisan route:list --json", "php artisan route:…"),
        (LogKind.SEARCH, 'grep "OpenFinanceCategory"', 'grep "OpenFinanceC…'),
        (LogKind.READ, "short.php", "short.php"),
    ],
)
def test_a_long_target_keeps_the_end_of_a_path_and_the_start_of_a_command(
    kind: LogKind, text: str, expected: str
):
    assert _fit_target(text, 19, kind) == expected


def test_a_fan_out_counts_as_one_step_in_the_numbering():
    state = CockpitState()
    state.configure_workflow("demo", steps=[("plan", "Planejar"), ("run", "Rodar"), ("end", "Fim")])
    state.apply_phase_statuses(
        steps=[
            {"id": "plan", "label": "Planejar"},
            {"id": "run:T1", "label": "Um"},
            {"id": "run:T2", "label": "Dois"},
            {"id": "end", "label": "Fim"},
        ]
    )

    assert [step_number(state, index) for index in range(len(state.phases))] == [1, 2, 2, 3]


def _ask_in(size: tuple[int, int], choices: int) -> dict[str, bool]:
    """Open a question in a bare stream of `size` and report how the dock was fitted."""
    from textual.app import App, ComposeResult

    from pulse.tui.widgets.choice_grid import ChoiceGrid
    from pulse.tui.widgets.prompt_dock import PromptDock

    state = CockpitState()
    state.configure_workflow("demo", label="Demo", steps=[("a", "Um")])
    request = PromptRequest(
        kind=PromptKind.SELECT,
        title="Esclarecimento",
        prompt="Qual?",
        choices=[(str(n), f"{chr(65 + n)}) Opção {n}") for n in range(choices)],
        future=Future(),
    )

    class Harness(App[None]):
        CSS = COCKPIT_CSS

        def compose(self) -> ComposeResult:
            yield LogStream(state, id="log-stream")

        def on_mount(self) -> None:
            self.query_one(LogStream).show_prompt(request, lambda _result: None)

    async def run() -> dict[str, bool]:
        app = Harness()
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            stream = app.query_one(LogStream)
            dock = app.query_one(PromptDock)
            return {
                "dense": app.query_one(ChoiceGrid).has_class("-dense"),
                "crowded": stream.has_class("-crowded"),
                "inside": dock.region.bottom <= size[1],
            }

    return asyncio.run(run())


def test_a_roomy_terminal_shows_full_cards_beside_the_log():
    assert _ask_in((120, 50), choices=4) == {"dense": False, "crowded": False, "inside": True}


def test_a_short_terminal_drops_card_borders_before_hiding_the_log():
    assert _ask_in((120, 32), choices=6) == {"dense": True, "crowded": False, "inside": True}


def test_a_tiny_terminal_hides_the_log_so_every_option_stays_on_screen():
    assert _ask_in((100, 22), choices=6) == {"dense": True, "crowded": True, "inside": True}
