"""
How text divides into grapheme clusters, the unit that counterweight measures, wraps and paints text in,
and how many terminal cells each cluster takes.
"""

from __future__ import annotations

from unicodedata import category
from unicodedata import iter_graphemes

from wcwidth import wcswidth

from counterweight._utils import cached

LINE_BREAKS = frozenset({"\n", "\r\n"})

DELETE = "\x7f"
SYMBOL_FOR_DELETE = "\N{SYMBOL FOR DELETE}"
SYMBOL_FOR_NULL = "\N{SYMBOL FOR NULL}"
REPLACEMENT_CHARACTER = "\N{REPLACEMENT CHARACTER}"


def graphemes(text: str) -> list[str]:
    """`text` split into extended grapheme clusters, the units a reader sees as one character."""
    # CRLF is the only ASCII cluster longer than one code point.
    if text.isascii() and "\r\n" not in text:
        return list(text)
    return [str(segment) for segment in iter_graphemes(text)]


@cached(maxsize=2**12)
def visible(grapheme: str) -> str:
    """
    `grapheme`, or a symbol standing in for it if it's a control character other than a line break,
    since writing a control character to the terminal runs it as a command rather than drawing it.

    C0 controls (including tab) and delete become their Control Pictures (`␉`, `␛`, `␡`),
    and C1 controls, which have none, become `�`.
    """
    if grapheme in LINE_BREAKS or category(grapheme[0]) != "Cc":
        return grapheme
    if grapheme == DELETE:
        return SYMBOL_FOR_DELETE
    if grapheme < " ":
        return chr(ord(SYMBOL_FOR_NULL) + ord(grapheme))
    return REPLACEMENT_CHARACTER


@cached(maxsize=2**12)
def grapheme_width(grapheme: str) -> int:
    """
    How many terminal cells a grapheme cluster takes as counterweight draws it,
    as [wcwidth](https://github.com/jquast/wcwidth) measures it:
    0 (zero-width spaces and joiners, bidirectional marks, a combining mark with nothing to combine with),
    1, or 2 (CJK, most emoji, flags).

    A line break takes none,
    and any other control character takes the one cell of the symbol `visible` draws it as.
    A string of several clusters that holds a control character raises `ValueError`.
    """
    if grapheme in LINE_BREAKS:
        return 0
    width = wcswidth(visible(grapheme))
    if width < 0:
        raise ValueError(f"{grapheme!r} is not one grapheme cluster, and holds a control character")
    return width
