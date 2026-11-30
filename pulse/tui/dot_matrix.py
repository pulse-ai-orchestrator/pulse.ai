"""Large dot-matrix numerals for the cockpit's clock.

Each glyph is a 5x7 grid. A lit pixel is two lower three-quarter blocks: two
cells wide reads as square, and the strip left empty on top of each row draws
the seams of an LED display.
"""

from __future__ import annotations

GLYPH_ROWS = 7
_PIXEL_ON = "▆▆"
_PIXEL_OFF = "  "
_GAP = "  "

_FONT: dict[str, tuple[str, ...]] = {
    "0": (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "1": ("..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."),
    "2": (".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"),
    "3": (".###.", "#...#", "....#", "..##.", "....#", "#...#", ".###."),
    "4": ("...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."),
    "5": ("#####", "#....", "####.", "....#", "....#", "#...#", ".###."),
    "6": ("..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."),
    "7": ("#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."),
    "8": (".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."),
    "9": (".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."),
    ":": (".", ".", "#", ".", "#", ".", "."),
    "-": ("...", "...", "...", "###", "...", "...", "..."),
    "h": ("#....", "#....", "#.##.", "##..#", "#...#", "#...#", "#...#"),
    "d": ("....#", "....#", ".####", "#...#", "#...#", "#...#", ".####"),
}


def supports(text: str) -> bool:
    return all(char in _FONT for char in text)


def width(text: str) -> int:
    """Terminal cells `render(text)` takes per row."""
    glyphs = [_FONT[char] for char in text]
    return sum(len(glyph[0]) * len(_PIXEL_ON) for glyph in glyphs) + len(_GAP) * max(
        0, len(glyphs) - 1
    )


def render(text: str) -> list[str]:
    """The rows of `text` in dot-matrix; every character must be in the font."""
    glyphs = [_FONT[char] for char in text]
    rows: list[str] = []
    for row in range(GLYPH_ROWS):
        cells = [
            "".join(_PIXEL_ON if pixel == "#" else _PIXEL_OFF for pixel in glyph[row])
            for glyph in glyphs
        ]
        rows.append(_GAP.join(cells).rstrip())
    return rows
