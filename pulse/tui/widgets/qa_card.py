"""An answered question in the log, drawn like the dock that asked it.

The live log and the history both keep only the question and the answer's
text (`A) label`, `A) x, B) y`, free text, `Sim`, `Cancelado`), so the card
shows the picks the answer names, not the options left unpicked.
"""

from __future__ import annotations

import re
import textwrap

from rich.text import Text

from pulse.tui import strings
from pulse.tui.palette import BG, BORDER, LIME, TEXT, TEXT_MUTED
from pulse.tui.prompt_theme import AWAITING, AWAITING_SOFT, DOCK_BG, DOCK_RULE, KEY_CAP
from pulse.tui.widgets.choice_grid import split_label

Pick = tuple[str, str]

# A multi-select answer joins its picks as `A) x, B) y`.
_NEXT_PICK = re.compile(r",\s+(?=[A-Za-z0-9]\)\s)")
_SIDE = 4
_CHIP_GAP = "  "
_MARK = "  ✓"
_TEXT_KEY = "›"
_CONFIRM_KEYS = {strings.YES: "S", strings.NO: "N"}


def answer_picks(answer: str) -> list[Pick]:
    """The answer as `(key, text)` picks; a free-text answer is one pick with no key."""
    reply = answer.strip()
    if reply in _CONFIRM_KEYS:
        return [(_CONFIRM_KEYS[reply], reply)]
    parts = [part.strip() for part in _NEXT_PICK.split(reply) if part.strip()]
    picks = [split_label(part) for part in parts]
    if picks and all(key for key, _text in picks):
        return picks
    return [("", reply)]


def qa_card(question: str, answer: str, width: int) -> Text:
    """The question in bold over its context, then the picks in a card, in a framed panel."""
    cancelled = answer.strip() in {"", strings.CANCELLED}
    inner = width - _SIDE
    rows = _question_rows(question, inner)
    rows.append(Text())
    rows.extend(_answer_card(answer, inner, cancelled=cancelled))
    title = Text(f"● {strings.QA_ANSWERED}", style=f"bold {AWAITING_SOFT}")
    if cancelled:
        title = Text(f"● {strings.QA_CANCELLED}", style=f"bold {TEXT_MUTED}")
    framed = _frame(rows, width, border=DOCK_RULE, title=title)
    card = Text()
    for line in framed:
        line.stylize_before(f"on {DOCK_BG}")
        card.append_text(line)
        card.append("\n")
    return card


def _question_rows(question: str, width: int) -> list[Text]:
    head, _newline, rest = question.strip().partition("\n")
    rows = [Text(line, style=f"bold {TEXT}") for line in _wrap(head, width)]
    for paragraph in rest.strip().splitlines():
        rows.extend(Text(line, style=TEXT_MUTED) for line in _wrap(paragraph, width))
    return rows


def _answer_card(answer: str, width: int, *, cancelled: bool) -> list[Text]:
    """The picks in a bordered card, lit like the dock's highlighted card."""
    inner = width - _SIDE
    if cancelled:
        chip_style, label_style, border = f"bold {TEXT} on {KEY_CAP}", TEXT_MUTED, BORDER
        picks: list[Pick] = [("·", strings.CANCELLED)]
    else:
        chip_style, label_style, border = f"bold {BG} on {AWAITING}", f"bold {TEXT}", AWAITING
        picks = answer_picks(answer)
    rows: list[Text] = []
    for key, text in picks:
        chip = Text(f" {key or _TEXT_KEY} ", style=chip_style)
        room = inner - chip.cell_len - len(_CHIP_GAP) - (0 if cancelled else len(_MARK))
        for index, line in enumerate(_wrap(text, room)):
            row = Text()
            if index == 0:
                row.append_text(chip)
            else:
                row.append(" " * chip.cell_len)
            row.append(_CHIP_GAP)
            row.append(line, style=label_style)
            if index == 0 and not cancelled:
                row.append(" " * max(0, room - len(line)))
                row.append(_MARK, style=f"bold {LIME}")
            rows.append(row)
    return _frame(rows, width, border=border)


def _frame(rows: list[Text], width: int, *, border: str, title: Text | None = None) -> list[Text]:
    """`rows` inside a rounded box `width` cells wide; `title` sits in the top edge."""
    inner = width - _SIDE
    top = Text("╭─", style=border)
    if title is not None:
        top.append(" ")
        top.append_text(title)
        top.append(" ")
    top.append("─" * max(0, width - top.cell_len - 1), style=border)
    top.append("╮", style=border)
    lines = [top]
    for row in rows:
        line = Text("│ ", style=border)
        line.append_text(row)
        line.append(" " * max(0, inner - row.cell_len))
        line.append(" │", style=border)
        lines.append(line)
    lines.append(Text(f"╰{'─' * (width - 2)}╯", style=border))
    return lines


def _wrap(text: str, width: int) -> list[str]:
    return textwrap.wrap(text, width=max(8, width), break_long_words=True) or [""]
