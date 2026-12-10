from __future__ import annotations

import pytest

from counterweight._graphemes import grapheme_width
from counterweight._graphemes import graphemes
from counterweight._graphemes import visible


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", []),
        ("ab c", ["a", "b", " ", "c"]),
        ("a\r\nb", ["a", "\r\n", "b"]),
        ("日本", ["日", "本"]),
        ("e\N{COMBINING ACUTE ACCENT}x", ["e\N{COMBINING ACUTE ACCENT}", "x"]),
        ("👩\N{ZERO WIDTH JOINER}💻!", ["👩\N{ZERO WIDTH JOINER}💻", "!"]),
        ("🇯🇵🇫🇷", ["🇯🇵", "🇫🇷"]),
        ("❤\N{VARIATION SELECTOR-16}a", ["❤\N{VARIATION SELECTOR-16}", "a"]),
    ],
    ids=["empty", "ascii", "crlf", "cjk", "combining-mark", "zwj-sequence", "flags", "variation-selector"],
)
def test_graphemes_splits_text_into_clusters(text: str, expected: list[str]) -> None:
    assert graphemes(text) == expected


@pytest.mark.parametrize(
    ("grapheme", "expected"),
    [
        ("a", 1),
        ("e\N{COMBINING ACUTE ACCENT}", 1),
        ("日", 2),
        ("👩\N{ZERO WIDTH JOINER}💻", 2),
        ("❤\N{VARIATION SELECTOR-16}", 2),
        ("🇯🇵", 2),
        ("\N{ZERO WIDTH SPACE}", 0),
        ("\N{LEFT-TO-RIGHT MARK}", 0),
        ("\N{COMBINING ACUTE ACCENT}", 0),
        ("\n", 0),
        ("\r\n", 0),
        ("\t", 1),
        ("\r", 1),
        ("\x00", 1),
        ("\x1b", 1),
        ("\x7f", 1),
        ("\x85", 1),
    ],
    ids=[
        "ascii",
        "combining-mark",
        "cjk-ideograph",
        "zwj-sequence",
        "emoji-presentation",
        "flag",
        "zero-width-space",
        "bidi-mark",
        "lone-combining-mark",
        "newline",
        "crlf",
        "tab-as-its-symbol",
        "lone-carriage-return-as-its-symbol",
        "null-as-its-symbol",
        "escape-as-its-symbol",
        "delete-as-its-symbol",
        "c1-control-as-the-replacement-character",
    ],
)
def test_grapheme_width(grapheme: str, expected: int) -> None:
    assert grapheme_width(grapheme) == expected


def test_grapheme_width_rejects_several_clusters_holding_a_control_character() -> None:
    with pytest.raises(ValueError, match="is not one grapheme cluster"):
        grapheme_width("a\x1b")


@pytest.mark.parametrize(
    ("grapheme", "expected"),
    [
        ("\t", "\N{SYMBOL FOR HORIZONTAL TABULATION}"),
        ("\x1b", "\N{SYMBOL FOR ESCAPE}"),
        ("\r", "\N{SYMBOL FOR CARRIAGE RETURN}"),
        ("\x00", "\N{SYMBOL FOR NULL}"),
        ("\x7f", "\N{SYMBOL FOR DELETE}"),
        ("\x85", "\N{REPLACEMENT CHARACTER}"),
        ("\n", "\n"),
        ("\r\n", "\r\n"),
        ("a", "a"),
        ("\N{ZERO WIDTH SPACE}", "\N{ZERO WIDTH SPACE}"),
    ],
    ids=["tab", "escape", "carriage-return", "null", "delete", "c1", "newline", "crlf", "ascii", "zero-width-space"],
)
def test_visible_replaces_control_characters_other_than_line_breaks(grapheme: str, expected: str) -> None:
    assert visible(grapheme) == expected
