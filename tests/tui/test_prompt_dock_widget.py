"""The prompt dock on its own: every answer kind reaches the run exactly once."""

from __future__ import annotations

import asyncio
from typing import Any

from pulse.tui import strings
from pulse.tui.adapters.prompt_bridge import PromptKind, PromptRequest
from pulse.tui.theme import COCKPIT_CSS
from pulse.tui.widgets.choice_grid import ChoiceGrid
from pulse.tui.widgets.prompt_dock import PromptDock


def _request(kind: PromptKind, **fields: Any) -> PromptRequest:
    values: dict[str, Any] = {
        "kind": kind,
        "title": "Questionnaire",
        "prompt": "Pick one",
        "choices": [],
        "future": None,
    }
    values.update(fields)
    return PromptRequest(**values)


def _harness(request: PromptRequest, answers: list[object | None]):
    from textual.app import App, ComposeResult

    class Harness(App[None]):
        CSS = COCKPIT_CSS

        def compose(self) -> ComposeResult:
            yield PromptDock(request, answers.append, id="dock")

    return Harness()


def _marked(app: Any) -> list[str]:
    return [card.id or "" for card in app.query(".choice") if card.has_class("-marked")]


def test_multi_select_marks_by_letter_and_space_and_sends_the_marked_set_on_enter():
    """Marks show on the cards; marking twice unmarks; only Enter answers."""
    request = _request(
        PromptKind.MULTI_SELECT,
        choices=[("a", "A) Alpha"), ("b", "B) Beta"), ("c", "C) Gamma")],
    )
    answers: list[object | None] = []

    async def run() -> None:
        app = _harness(request, answers)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            dock = app.query_one(PromptDock)
            assert app.query_one("#prompt-options", ChoiceGrid).has_focus
            assert str(dock.query_one(".prompt-hint").render()) == strings.PROMPT_HINT_MULTI_SELECT

            await pilot.press("a", "b", "a")
            await pilot.pause()
            assert answers == [], "a letter marks, it does not answer"
            assert _marked(app) == ["choice-1"]

            await pilot.press("down", "space")
            await pilot.pause()
            assert _marked(app) == ["choice-1", "choice-2"]

            await pilot.press("enter")
            await pilot.pause()

    asyncio.run(run())

    assert len(answers) == 1
    assert sorted(answers[0]) == ["b", "c"]  # type: ignore[arg-type]  # list from the dock


def test_escape_cancels_a_multi_select_with_marks():
    """Cancelling is an answer too: the run must not wait forever on a closed dock."""
    request = _request(PromptKind.MULTI_SELECT, choices=[("a", "A) Alpha")])
    answers: list[object | None] = []

    async def run() -> None:
        app = _harness(request, answers)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            await pilot.press("a", "escape")
            await pilot.pause()

    asyncio.run(run())

    assert answers == [None]


def test_confirm_starts_on_yes_under_the_default_title_and_answers_true():
    """An untitled question still gets a heading; Enter on the first card approves."""
    request = _request(PromptKind.CONFIRM, title="", prompt="Allow write?")
    answers: list[object | None] = []

    async def run() -> None:
        app = _harness(request, answers)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            dock = app.query_one(PromptDock)
            assert app.query_one("#prompt-options", ChoiceGrid).has_focus
            assert app.query_one("#choice-0").has_class("-highlighted")
            title = str(dock.query_one(".prompt-title").render())
            assert (
                title == f"● {strings.PROMPT_AWAITING}  ·  {strings.PROMPT_DEFAULT_TITLE.upper()}"
            )
            assert str(dock.query_one(".prompt-text").render()) == "Allow write?"

            await pilot.press("enter")
            await pilot.pause()

    asyncio.run(run())

    assert answers == [True]


def test_confirm_defaulting_to_no_starts_there_and_answers_by_letter():
    request = _request(PromptKind.CONFIRM, prompt="Discard the patch?", default=False)
    answers: list[object | None] = []

    async def run() -> None:
        app = _harness(request, answers)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            assert app.query_one("#choice-1").has_class("-highlighted")
            await pilot.press("s")
            await pilot.pause()

    asyncio.run(run())

    assert answers == [True]


def test_arrows_walk_the_cards_by_row_and_by_column():
    """Short labels sit in two columns: down skips a row, right moves to the neighbour."""
    request = _request(
        PromptKind.SELECT,
        choices=[("a", "A) Um"), ("b", "B) Dois"), ("c", "C) Três"), ("d", "D) Quatro")],
    )
    answers: list[object | None] = []

    async def run() -> None:
        app = _harness(request, answers)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            grid = app.query_one("#prompt-options", ChoiceGrid)
            await pilot.press("down")
            assert grid.highlighted == 2
            await pilot.press("right")
            assert grid.highlighted == 3
            await pilot.press("down")
            assert grid.highlighted == 3, "the last row has nowhere to go"
            await pilot.press("enter")
            await pilot.pause()

    asyncio.run(run())

    assert answers == ["d"]


def test_clicking_a_card_picks_it():
    request = _request(PromptKind.SELECT, choices=[("a", "A) Um"), ("b", "B) Dois")])
    answers: list[object | None] = []

    async def run() -> None:
        app = _harness(request, answers)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            await pilot.click("#choice-1")
            await pilot.pause()

    asyncio.run(run())

    assert answers == ["b"]


def test_select_ignores_keys_that_are_not_on_screen_and_maps_blank_ids_to_none():
    """Only the letters shown pick an option; an option without an id answers nothing."""
    request = _request(
        PromptKind.SELECT,
        choices=[("keep", "A) Keep"), ("", "B) Nothing")],
    )
    answers: list[object | None] = []

    async def run() -> None:
        app = _harness(request, answers)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            await pilot.press("z")
            await pilot.pause()
            assert answers == []

            await pilot.press("b")
            await pilot.pause()

    asyncio.run(run())

    assert answers == [None]


def test_text_prompt_starts_empty_without_default_and_submits_the_typed_value():
    request = _request(PromptKind.TEXT, prompt="Describe it")
    answers: list[object | None] = []

    async def run() -> None:
        from textual.widgets import Input

        app = _harness(request, answers)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            field = app.query_one("#prompt-input", Input)
            assert field.has_focus
            assert field.value == ""
            assert field.placeholder == strings.PROMPT_INPUT_PLACEHOLDER

            await pilot.press("o", "k")
            await pilot.press("enter")
            await pilot.pause()

    asyncio.run(run())

    assert answers == ["ok"]


def test_escape_cancels_once_and_leaves_the_app_responsive():
    """The dock's own flag shadowed Textual's `_closed`: answering detached it and Esc hung."""
    request = _request(PromptKind.TEXT, prompt="Why?")
    answers: list[object | None] = []

    async def run() -> None:
        app = _harness(request, answers)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            assert app.query_one(PromptDock).is_attached

    asyncio.run(asyncio.wait_for(run(), timeout=10))
    assert answers == [None]
