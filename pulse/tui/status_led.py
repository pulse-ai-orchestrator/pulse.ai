from __future__ import annotations

from enum import Enum

from rich.text import Text

from pulse.history.status_labels import normalize, status_color, status_label
from pulse.tui.palette import TEXT_MUTED

# States that need the user's eyes light the label too, not just the dot.
_ALERTS = frozenset({"awaiting_input", "awaiting_approval", "failed", "blocked"})


def status_led(status: str | Enum) -> Text:
    """A status as an indicator light: a colored dot and a quiet uppercase label."""
    color = status_color(status)
    led = Text()
    led.append("● ", style=color)
    label_style = color if normalize(status) in _ALERTS else TEXT_MUTED
    led.append(status_label(status).upper(), style=label_style)
    return led
