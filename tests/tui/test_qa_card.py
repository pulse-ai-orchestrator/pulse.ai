"""An answered question in the log reads like the dock that asked it."""

from __future__ import annotations

import pytest

from pulse.history.prompt_detail import build_prompt_qa
from pulse.tui import strings
from pulse.tui.state import CockpitState, LogEntry, LogKind
from pulse.tui.widgets.log_stream import LogStream
from pulse.tui.widgets.qa_card import answer_picks, qa_card

ASK = "respond_to_ask_question"


@pytest.mark.parametrize(
    ("answer", "picks"),
    [
        ("B) Go", [("B", "Go")]),
        ("A) Python, B) Go", [("A", "Python"), ("B", "Go")]),
        ("B) Go — com generics, sem cgo", [("B", "Go — com generics, sem cgo")]),
        ("Sem categoria, por favor", [("", "Sem categoria, por favor")]),
        (strings.YES, [("S", strings.YES)]),
        (strings.NO, [("N", strings.NO)]),
        ("a) minúscula", [("A", "minúscula")]),
    ],
)
def test_an_answer_names_its_picks_without_splitting_free_text(answer: str, picks: list):
    assert answer_picks(answer) == picks


def test_every_answer_the_history_records_reads_back_as_lettered_picks():
    """The history builder and the card must agree on the answer's shape."""
    question = {
        "id": "q",
        "prompt": "Qual stack?",
        "allowMultiple": True,
        "options": [{"id": "py", "label": "Python"}, {"id": "go", "label": "Go"}],
    }
    result = {
        "outcome": {
            "outcome": "answered",
            "answers": [{"questionId": "q", "selectedOptionIds": ["py", "go::sem cgo"]}],
        }
    }
    [(_prompt, answer)] = build_prompt_qa(ASK, ({"questions": [question]},), {}, result)

    assert answer_picks(answer) == [("A", "Python"), ("B", "Go — sem cgo")]


def test_the_card_frame_stays_square_when_question_and_answer_wrap():
    long = "Como a exclusão de uma categoria deve tratar os lançamentos já classificados nela?"
    card = qa_card(f"{long}\nContexto: {long}", f"A) {long}", width=48)

    lines = card.plain.splitlines()
    assert {len(line) for line in lines} == {48}
    assert lines[0].startswith("╭─ ● ")
    assert lines[-1].startswith("╰")
    assert strings.QA_ANSWERED in lines[0]
    assert sum("✓" in line for line in lines) == 1, "one mark per pick, on its first line"


def test_a_cancelled_question_says_so_and_marks_nothing():
    card = qa_card("Permitir escrita?", strings.CANCELLED, width=40).plain

    assert strings.QA_CANCELLED in card
    assert strings.CANCELLED in card
    assert "✓" not in card


def test_an_answer_without_its_question_keeps_the_plain_bubble():
    """A trimmed log can start on an answer; it must still show, not vanish into a card."""
    state = CockpitState()
    state.configure_workflow("demo", steps=[("a", "Um")])
    state.entries = [
        LogEntry(kind=LogKind.ANSWER, title=strings.ANSWER, body="B) Go", phase_id="a")
    ]

    plain = LogStream(state)._render_entries(state).plain

    assert strings.ANSWER in plain
    assert "B) Go" in plain
    assert strings.QA_ANSWERED not in plain
