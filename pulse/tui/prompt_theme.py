"""Question dock CSS, warmed toward the awaiting amber so it reads apart from the log."""

from __future__ import annotations

from pulse.history.status_labels import status_color
from pulse.tui.palette import BG, LIME, TEXT, TEXT_MUTED

AWAITING = status_color("awaiting_input")
AWAITING_SOFT = "#A88A52"
DOCK_BG = "#191612"
DOCK_HEAD = "#1F1A13"
DOCK_RULE = "#3A3022"
DOCK_CARD = "#1F1C17"
DOCK_CARD_ON = "#2A2216"
KEY_CAP = "#2E2E32"

PROMPT_CSS = f"""
PromptDock {{
    width: 100%;
    height: 100%;
    layout: vertical;
    background: {DOCK_BG};
    border: round {AWAITING};
    padding: 0;
}}

PromptDock #prompt-head {{
    height: 2;
    background: {DOCK_HEAD};
    border-bottom: solid {DOCK_RULE};
    padding: 0 2;
}}

PromptDock .prompt-title {{
    width: 1fr;
    height: 1;
    color: {AWAITING};
    text-style: bold;
    text-wrap: nowrap;
    text-overflow: ellipsis;
}}

PromptDock .prompt-step {{
    width: auto;
    margin-left: 2;
    color: {AWAITING_SOFT};
}}

PromptDock #prompt-body {{
    height: 1fr;
    padding: 1 2 1 2;
    background: {DOCK_BG};
    scrollbar-size-vertical: 1;
    scrollbar-color: {DOCK_RULE};
    scrollbar-background: {DOCK_BG};
}}

PromptDock .prompt-text {{
    height: auto;
    margin-bottom: 1;
}}

PromptDock Input {{
    margin: 0;
    background: {DOCK_CARD};
    border: round {DOCK_RULE};
    color: {TEXT};
}}

PromptDock Input:focus {{
    border: round {AWAITING};
}}

PromptDock #prompt-foot {{
    height: 1;
    padding: 0 2;
    background: {DOCK_BG};
}}

PromptDock .prompt-shell {{
    width: 1fr;
    height: 1;
    overflow: hidden;
}}

PromptDock .prompt-hint {{
    width: auto;
    margin-left: 1;
    color: {TEXT_MUTED};
}}

ChoiceGrid {{
    layout: grid;
    grid-size: 1;
    grid-gutter: 0 1;
    grid-rows: auto;
    height: auto;
    background: {DOCK_BG};
}}

ChoiceGrid .choice {{
    height: auto;
    background: {DOCK_CARD};
    border: round {DOCK_RULE};
    padding: 0 1;
}}

ChoiceGrid.-dense .choice {{
    border: none;
    padding: 0 1;
}}

ChoiceGrid.-dense .choice.-highlighted {{
    border: none;
}}

ChoiceGrid .choice-key {{
    width: 3;
    height: 1;
    background: {KEY_CAP};
    color: {TEXT};
    text-style: bold;
    text-align: center;
    margin-right: 2;
}}

ChoiceGrid .choice-label {{
    width: 1fr;
    height: auto;
    color: {TEXT};
}}

ChoiceGrid .choice-hint {{
    display: none;
    width: auto;
    height: 1;
    margin-left: 2;
    color: {AWAITING_SOFT};
}}

ChoiceGrid .choice.-highlighted {{
    border: round {AWAITING};
    background: {DOCK_CARD_ON};
}}

ChoiceGrid .choice.-highlighted .choice-key {{
    background: {AWAITING};
    color: {BG};
}}

ChoiceGrid .choice.-highlighted .choice-label {{
    text-style: bold;
}}

ChoiceGrid .choice.-highlighted .choice-hint {{
    display: block;
}}

ChoiceGrid.-multiple .choice .choice-hint {{
    display: none;
    color: {LIME};
}}

ChoiceGrid.-multiple .choice.-marked .choice-hint {{
    display: block;
}}

ChoiceGrid .choice.-marked .choice-key {{
    background: {LIME};
    color: {BG};
}}

"""
