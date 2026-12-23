import io
from collections.abc import Callable
from collections.abc import Iterator
from collections.abc import Sequence
from textwrap import dedent

import pytest
import waxy
from markdown_it.tree import SyntaxTreeNode
from mdit_py_plugins.deflist import deflist_plugin
from mdit_py_plugins.superscript import superscript_plugin

from counterweight import app
from counterweight.components import Component
from counterweight.components import component
from counterweight.controls import Quit
from counterweight.controls import Screenshot
from counterweight.elements import AnyElement
from counterweight.elements import Chunk
from counterweight.elements import Div
from counterweight.elements import Text
from counterweight.events import AnyEvent
from counterweight.events import MouseScrolledDown
from counterweight.events import MouseScrolledLeft
from counterweight.events import MouseScrolledRight
from counterweight.geometry import Position
from counterweight.handlers import scroll_on_wheel
from counterweight.highlighting import code_block
from counterweight.highlighting import code_style
from counterweight.highlighting import highlight
from counterweight.markdown import BLOCK_RENDERERS
from counterweight.markdown import SPAN_RENDERERS
from counterweight.markdown import MarkdownContext
from counterweight.markdown import MarkdownStyles
from counterweight.markdown import markdown
from counterweight.markdown import markdown_document
from counterweight.markdown import markdown_parser
from counterweight.styles import CellStyle
from counterweight.styles.utilities import border
from counterweight.styles.utilities import border_left
from counterweight.styles.utilities import border_light
from counterweight.styles.utilities import col
from counterweight.styles.utilities import display_none
from counterweight.styles.utilities import height
from counterweight.styles.utilities import max_content_width
from counterweight.styles.utilities import overflow_x_hidden
from counterweight.styles.utilities import overflow_y_scroll
from counterweight.styles.utilities import pad_left
from counterweight.styles.utilities import pad_x
from counterweight.styles.utilities import text_justify_left
from counterweight.styles.utilities import text_wrap_none
from counterweight.styles.utilities import text_wrap_stable


async def render(
    source: str,
    width: int,
    styles: MarkdownStyles = MarkdownStyles(),
    events: Sequence[AnyEvent] = (),
    height: int = 40,
) -> str:
    """
    The screen after `events`, with the document in a column that scrolls vertically with the wheel,
    as a page in a browser does.
    """

    @component
    def root() -> Div:
        return Div(
            style=col | overflow_y_scroll,
            on_input=scroll_on_wheel(),
            children=(markdown(dedent(source), styles),),
        )

    capture = io.StringIO()
    await app(
        root(),
        headless=True,
        dimensions=(width, height),
        autopilot=[*events, Screenshot.to_stream(capture, ansi=False), Quit()],
        check_purity=True,
    )
    return "\n".join(line.rstrip() for line in capture.getvalue().rstrip().split("\n"))


DEFAULT_STYLES = MarkdownStyles()


def walk(element: AnyElement) -> Iterator[AnyElement]:
    yield element
    if isinstance(element, Div):
        for child in element.children:
            assert isinstance(child, Div | Text)
            yield from walk(child)


def texts(source: str, styles: MarkdownStyles = MarkdownStyles()) -> list[Text]:
    return [element for element in walk(markdown(dedent(source), styles)) if isinstance(element, Text)]


def chunks(source: str, styles: MarkdownStyles = MarkdownStyles()) -> list[Chunk]:
    (text,) = texts(source, styles)
    assert not isinstance(text.content, str)
    return list(text.content)


def chunk_for(source: str, content: str) -> Chunk:
    (chunk,) = (chunk for chunk in chunks(source) if chunk.content == content)
    return chunk


async def test_paragraphs_wrap_and_are_separated_by_a_blank_line() -> None:
    source = """\
        The quick brown fox
        jumps over the lazy dog.

        Second paragraph.
        """

    assert await render(source, 20) == dedent(
        """\
        The quick brown fox
        jumps over the lazy
        dog.

        Second paragraph."""
    )


async def test_hard_break_starts_a_new_line() -> None:
    assert await render("one  \ntwo\n", 20) == "one\ntwo"


async def test_block_gap_sets_the_rows_between_blocks() -> None:
    assert await render("one\n\ntwo\n", 20, MarkdownStyles(block_gap=0)) == "one\ntwo"


@pytest.mark.parametrize("level", range(1, 7))
def test_each_heading_level_has_its_own_style(level: int) -> None:
    (heading,) = texts(f"{'#' * level} Title\n")

    assert heading.style == getattr(MarkdownStyles(), f"heading_{level}")
    assert heading.content == (Chunk(content="Title"),)


@pytest.mark.parametrize("source", ["# *a*\n", "| *a* |\n|---|\n"])
def test_inline_spans_are_styled_in_headings_and_table_cells(source: str) -> None:
    assert chunk_for(source, "a").style == MarkdownStyles().emphasis


def test_nested_emphasis_merges_styles() -> None:
    assert chunk_for("***both***\n", "both").style == CellStyle(bold=True, italic=True)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("**`a`**\n", DEFAULT_STYLES.strong | DEFAULT_STYLES.code_inline),
        ("~~`a`~~\n", DEFAULT_STYLES.strikethrough | DEFAULT_STYLES.code_inline),
        ("[`a`](x)\n", DEFAULT_STYLES.link | CellStyle(link="x") | DEFAULT_STYLES.code_inline),
        ("![[`a`](x)](cat.png)\n", DEFAULT_STYLES.image | CellStyle(link="cat.png") | DEFAULT_STYLES.code_inline),
    ],
)
def test_spans_inside_spans_merge_their_styles(source: str, expected: CellStyle) -> None:
    assert chunk_for(source, "a").style == expected


@pytest.mark.parametrize(("source", "line_break"), [("*a\nb*\n", " "), ("*a  \nb*\n", "\n")])
def test_line_break_inside_a_span_takes_its_style(source: str, line_break: str) -> None:
    emphasis = MarkdownStyles().emphasis

    assert chunks(source) == [
        Chunk(content="a", style=emphasis),
        Chunk(content=line_break, style=emphasis),
        Chunk(content="b", style=emphasis),
    ]


@pytest.mark.parametrize(
    ("source", "content", "field"),
    [
        ("*a*\n", "a", "emphasis"),
        ("**a**\n", "a", "strong"),
        ("~~a~~\n", "a", "strikethrough"),
        ("~a~\n", "a", "strikethrough"),
        ("`a`\n", "a", "code_inline"),
    ],
)
def test_inline_spans_are_styled(source: str, content: str, field: str) -> None:
    assert chunk_for(source, content).style == getattr(MarkdownStyles(), field)


@pytest.mark.parametrize("source", ["$a*b*c$\n", "$$a*b*c$$\n"])
def test_inline_math_is_shown_as_written(source: str) -> None:
    assert chunks(f"x {source}") == [Chunk(content="x "), Chunk(content="a*b*c", style=MarkdownStyles().math_inline)]


@pytest.mark.parametrize(
    "source",
    [
        "It costs $5 and $10.",
        "Between $20,000 and $30,000.",
        "$x$5",
        "$ x $",
    ],
)
def test_dollars_that_pandoc_would_not_parse_as_math_are_text(source: str) -> None:
    assert chunks(f"{source}\n") == [Chunk(content=source)]


async def test_display_math_is_shown_as_written_and_centered() -> None:
    source = """\
        $$
        a^2 + b^2
        $$
        """

    assert await render(source, 15) == "   a^2 + b^2"
    (math,) = texts(source)
    assert math.style == MarkdownStyles().math_block


@pytest.mark.parametrize("source", ["$$\n  y = 1\nx = X\n$$\n", "$$\n  y = 1\nx = X\n$$ (eq)\n"])
def test_display_math_keeps_its_lines_as_written(source: str) -> None:
    assert texts(source)[0].content == "  y = 1\nx = X"


@pytest.mark.parametrize(("width", "expected"), [(15, "   x = 1   (eq)"), (10, "x = 1 (eq)")])
async def test_display_math_label_is_to_its_right(width: int, expected: str) -> None:
    assert await render("$$x = 1$$ (eq)\n", width) == expected


def test_display_math_label_is_styled() -> None:
    (_, label) = texts("$$x = 1$$ (eq)\n")

    assert label == Text(content="(eq)", style=MarkdownStyles().math_label)


def test_link_text_is_a_hyperlink_to_its_destination() -> None:
    link = chunk_for("see [the docs](https://example.com/docs) here\n", "the docs")

    assert link.style == MarkdownStyles().link | CellStyle(link="https://example.com/docs")


def test_link_destination_is_percent_encoded() -> None:
    assert chunk_for("[x](https://example.com/é)\n", "x").style.link == "https://example.com/%C3%A9"


def test_autolink_is_a_hyperlink() -> None:
    assert chunk_for("<https://example.com>\n", "https://example.com").style.link == "https://example.com"


@pytest.mark.parametrize(
    ("text", "destination"),
    [
        ("https://example.com/a", "https://example.com/a"),
        ("www.example.com", "http://www.example.com"),
        ("someone@example.com", "mailto:someone@example.com"),
    ],
)
def test_bare_url_is_a_hyperlink(text: str, destination: str) -> None:
    link = chunk_for(f"see {text} here\n", text)

    assert link.style == MarkdownStyles().link | CellStyle(link=destination)


@pytest.mark.parametrize("text", ["www.example.com", "https://example.com", "someone@example.com"])
def test_link_whose_text_is_a_bare_url_links_to_its_destination(text: str) -> None:
    link = chunk_for(f"see [{text}](https://example.com/docs) here\n", text)

    assert link.style == MarkdownStyles().link | CellStyle(link="https://example.com/docs")


def test_empty_link_destination_is_not_a_hyperlink() -> None:
    assert chunk_for("[x]()\n", "x").style.link is None


def test_unsafe_link_is_left_as_text() -> None:
    assert [chunk.content for chunk in chunks("[x](javascript:alert(1))\n")] == ["[x](javascript:alert(1))"]


def test_image_alt_text_is_a_hyperlink_to_the_image() -> None:
    image = chunk_for("![a cat](cat.png)\n", "a cat")

    assert image.style == MarkdownStyles().image | CellStyle(link="cat.png")


@pytest.mark.parametrize(
    ("description", "text"),
    [
        ("www.example.com", "www.example.com"),
        ("https://example.com", "https://example.com"),
        ("someone@example.com", "someone@example.com"),
        ("[a cat](https://example.com/cats)", "a cat"),
        ("*see www.example.com*", "www.example.com"),
    ],
)
def test_link_in_image_description_is_drawn_as_the_rest_of_the_description(description: str, text: str) -> None:
    image = chunk_for(f"![{description}](cat.png)\n", text)

    assert image.style == MarkdownStyles().image | CellStyle(link="cat.png")


def test_inline_html_is_shown_as_written() -> None:
    assert "".join(chunk.content for chunk in chunks("a <b>b</b>\n")) == "a <b>b</b>"


async def test_html_block_is_shown_as_written() -> None:
    assert await render("<div>\nhi\n</div>\n", 20) == "<div>\nhi\n</div>"


def test_html_block_is_styled_without_its_last_line_break() -> None:
    assert texts("<div>\nhi\n</div>\n") == [Text(content="<div>\nhi\n</div>", style=MarkdownStyles().html_block)]


async def test_block_quote_has_a_bar_and_styles_its_text() -> None:
    source = "> one\n>\n> two\n"

    assert await render(source, 20) == "│ one\n│\n│ two"
    assert {chunk.style for text in texts(source) for chunk in text.content if isinstance(chunk, Chunk)} == {
        MarkdownStyles().block_quote_text
    }


async def test_tight_list_has_no_gaps_and_nests() -> None:
    source = """\
        - one
        - two
          - nested
        - three
        """

    assert await render(source, 20) == dedent(
        """\
        • one
        • two
          ◦ nested
        • three"""
    )


async def test_loose_list_has_gaps_between_items() -> None:
    assert await render("- one\n\n- two\n", 20) == "• one\n\n• two"


async def test_loose_list_item_blocks_are_separated_by_a_blank_line() -> None:
    assert await render("- one\n\n  two\n", 20) == "• one\n\n  two"


async def test_list_item_text_wraps_beside_its_marker() -> None:
    assert await render("- one two three four\n", 12) == "• one two\n  three four"


async def test_list_item_with_no_room_beside_its_marker_stays_inside_its_box() -> None:
    styles = MarkdownStyles(document=border | border_light)

    assert await render("- ab\n", 4, styles) == "┌──┐\n│• │\n└──┘"


@pytest.mark.parametrize(("source", "marker"), [("- a\n", "•"), ("1. a\n", "1."), ("1. [ ] a\n", "1.")])
def test_list_markers_are_styled(source: str, marker: str) -> None:
    assert texts(source)[0] == Text(content=marker, style=MarkdownStyles().list_marker)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("- a\n\n  > - b\n", "• a\n\n  │ ◦ b"),
        ("- a\n\n  > [!NOTE]\n  > - b\n", "• a\n\n  │ Note\n  │ ◦ b"),
        ("a[^x]\n\n[^x]: - b\n", "a[1]\n\n────────\n[1] • b"),
    ],
)
async def test_list_inside_another_block_takes_the_bullet_for_its_depth(source: str, expected: str) -> None:
    assert await render(source, 8) == expected


async def test_bullets_cycle_with_depth() -> None:
    source = """\
        - a
          - b
            - c
              - d
        """

    assert await render(source, 20, MarkdownStyles(bullets=("*", "-"))) == dedent(
        """\
        * a
          - b
            * c
              - d"""
    )


async def test_ordered_list_counts_from_its_start_with_markers_aligned_right() -> None:
    source = "".join(f"{n}. item\n" for n in range(9, 12))

    assert await render(source, 20) == " 9. item\n10. item\n11. item"


async def test_task_boxes_take_the_place_of_bullets() -> None:
    source = """\
        - [x] done
        - [ ] not done
        - plain
        """

    assert await render(source, 20) == "☑ done\n☐ not done\n• plain"


async def test_task_boxes_follow_numbers() -> None:
    assert await render("1. [x] done\n2. [ ] not done\n", 20) == "1. ☑ done\n2. ☐ not done"


async def test_task_boxes_are_configurable() -> None:
    styles = MarkdownStyles(unchecked_task="[ ]", checked_task="[x]")

    assert await render("- [x] a\n- [ ] b\n", 20, styles) == "[x] a\n[ ] b"


def test_checked_task_box_is_styled() -> None:
    checked, _, unchecked, _ = texts("- [x] a\n- [ ] b\n")

    styles = MarkdownStyles()
    assert checked.style == styles.list_marker | styles.checked_task_marker
    assert unchecked.style == styles.list_marker


@pytest.mark.parametrize("kind", ["note", "tip", "important", "warning", "caution"])
def test_alert_is_styled_by_its_kind(kind: str) -> None:
    alert = markdown(f"> [!{kind.upper()}]\n> body\n").children[0]
    assert isinstance(alert, Div)
    title = alert.children[0]

    styles = MarkdownStyles()
    kind_style = getattr(styles, f"alert_{kind}")
    assert alert.style == col | styles.alert | kind_style
    assert title == Text(content=(Chunk(content=kind.title()),), style=styles.alert_title | kind_style)


async def test_alert_shows_its_title_above_its_blocks() -> None:
    assert await render("> [!tip]\n> one\n>\n> two\n", 20) == "│ Tip\n│ one\n│\n│ two"


async def test_unknown_alert_kind_is_a_block_quote() -> None:
    assert await render("> [!HINT]\n> body\n", 20) == "│ [!HINT] body"


async def test_footnotes_are_numbered_in_the_order_they_are_referenced() -> None:
    source = """\
        b[^b] a[^a] b[^b]

        [^a]: A.
        [^b]: B.
        """

    assert await render(source, 12) == dedent(
        """\
        b[1] a[2]
        b[1]

        ────────────
        [1] B.
        [2] A."""
    )


def test_footnote_numbers_are_styled() -> None:
    paragraph, number, definition = texts("a[^x]\n\n[^x]: X.\n")

    footnote_ref = MarkdownStyles().footnote_ref
    assert paragraph.content == (Chunk(content="a"), Chunk(content="[1]", style=footnote_ref))
    assert number.content == (Chunk(content="[1]", style=footnote_ref),)
    assert definition.content == (Chunk(content="X."),)


async def test_footnote_ending_in_code_drops_its_back_link() -> None:
    source = """\
        a[^x]

        [^x]:
            ```
            code
            ```
        """

    assert await render(source, 10) == "a[1]\n\n──────────\n[1]  code"


async def test_footnote_paragraphs_are_separated_by_a_blank_line() -> None:
    source = """\
        a[^x]

        [^x]: one

            two
        """

    assert await render(source, 10) == "a[1]\n\n──────────\n[1] one\n\n    two"


def test_front_matter_is_dim_yaml_in_the_code_theme() -> None:
    styles = MarkdownStyles(code_theme="monokai")

    (front_matter, _) = texts("---\nkey: value\n---\n\nbody\n", styles)

    assert front_matter == code_block(
        "key: value", "yaml", theme="monokai", style=styles.code_block_text | styles.front_matter_text
    )


async def test_front_matter_box_is_styled_over_the_code_block_box() -> None:
    styles = MarkdownStyles(code_block=pad_x(2), front_matter=pad_left(4))

    assert await render("---\nkey: value\n---\n", 20, styles) == "    key: value"


async def test_front_matter_can_be_hidden() -> None:
    assert await render("---\nkey: value\n---\n\nbody\n", 20, MarkdownStyles(front_matter=display_none)) == "body"


async def test_fenced_code_is_highlighted_in_its_language() -> None:
    (block,) = texts("```python\nx = 1\n```\n")

    styles = MarkdownStyles()
    assert block == code_block("x = 1", "python", theme=styles.code_theme, style=styles.code_block_text)


def test_code_block_box_is_drawn_on_the_code_theme_background() -> None:
    box = markdown("```\nx = 1\n```\n", MarkdownStyles(code_theme="monokai")).children[0]

    assert isinstance(box, Div)
    assert box.style.content_color == code_style("monokai").content_color
    assert box.style.padding_color == code_style("monokai").padding_color


@pytest.mark.parametrize("info", ["", "not-a-real-language", "  "])
def test_fenced_code_without_a_known_language_is_plain(info: str) -> None:
    (block,) = texts(f"```{info}\nx = 1\n```\n", MarkdownStyles(code_theme="monokai", code_block_text=pad_x(2)))

    assert block == code_block("x = 1", "text", theme="monokai", style=pad_x(2))


def test_info_string_words_after_the_language_are_ignored() -> None:
    (block,) = texts("```python title=x.py linenums=1\nx = 1\n```\n")

    assert block.content == highlight("x = 1", "python")


def test_code_theme_is_used_for_fences() -> None:
    (block,) = texts("```python\nx = 1\n```\n", MarkdownStyles(code_theme="monokai"))

    assert block.content == highlight("x = 1", "python", theme="monokai")


async def test_indented_code_keeps_its_lines() -> None:
    assert await render("p\n\n    a\n      b\n", 20) == "p\n\n a\n   b"


LONG_CODE = """\
```
short
0123456789abcdefghij
```
"""


async def test_code_line_wider_than_the_document_is_cut_off_at_its_edge() -> None:
    assert await render(LONG_CODE, 12) == " short\n 0123456789a"


async def test_code_block_scrolls_sideways_with_the_wheel() -> None:
    wheel = MouseScrolledRight(absolute=Position(x=3, y=1))

    assert await render(LONG_CODE, 12, events=[wheel]) == "ort\n23456789abcd"


async def test_code_block_scrolls_back_with_the_wheel() -> None:
    right = MouseScrolledRight(absolute=Position(x=3, y=1))
    left = MouseScrolledLeft(absolute=Position(x=3, y=1))

    assert await render(LONG_CODE, 12, events=[right, right, left]) == "ort\n23456789abcd"


async def test_code_block_scrolled_to_its_end_shows_its_padding() -> None:
    wheel = MouseScrolledRight(absolute=Position(x=3, y=1))

    assert await render(LONG_CODE, 12, events=[wheel] * 4) == "\n9abcdefghij"


async def test_vertical_wheel_over_a_code_block_scrolls_the_page() -> None:
    source = LONG_CODE + "\n" + "\n\n".join(f"p{n}" for n in range(3)) + "\n"

    assert await render(source, 12, events=[MouseScrolledDown(absolute=Position(x=3, y=1))], height=4) == "p0\n\np1"


async def test_code_block_whose_style_turns_scrolling_off_ignores_the_wheel() -> None:
    styles = MarkdownStyles(code_block=pad_x(1) | overflow_x_hidden)

    assert await render(LONG_CODE, 12, styles, events=[MouseScrolledRight(absolute=Position(x=3, y=1))]) == (
        " short\n 0123456789a"
    )


async def test_code_block_text_style_can_wrap_long_lines() -> None:
    source = """\
        ```
        one two three
        ```
        """

    assert await render(source, 10, MarkdownStyles(code_block_text=text_wrap_stable)) == " one two\n three"


async def test_code_block_keeps_its_lines_in_a_document_too_short_for_it() -> None:
    source = "a\n\n```\none\ntwo\nthree\n```\n\nb\n"

    assert await render(source, 10, MarkdownStyles(document=height(3))) == "a\n\n one\n two\n three\n\nb"


async def test_thematic_break_is_a_line_across() -> None:
    assert await render("a\n\n---\n\nb\n", 5) == "a\n\n─────\n\nb"


async def test_table_collapses_borders_and_aligns_columns() -> None:
    source = """\
        | Left | Middle | Right |
        |:-----|:------:|------:|
        | a | b | c |
        """

    assert await render(source, 40) == dedent(
        """\
        ┌──────┬────────┬───────┐
        │ Left │ Middle │ Right │
        ├──────┼────────┼───────┤
        │ a    │    b   │     c │
        └──────┴────────┴───────┘"""
    )


def test_table_header_cells_are_styled() -> None:
    header, body = texts("| h |\n|---|\n| b |\n")

    styles = MarkdownStyles()
    assert header.style == styles.table_cell_text | styles.table_header | text_justify_left
    assert body.style == styles.table_cell_text | text_justify_left


async def test_table_cells_wrap_when_the_table_is_narrow() -> None:
    source = """\
        | a | b |
        |---|---|
        | one two | x |
        """

    assert await render(source, 11) == dedent(
        """\
        ┌─────┬───┐
        │ a   │ b │
        ├─────┼───┤
        │ one │ x │
        │ two │   │
        └─────┴───┘"""
    )


TABLE = """\
    | a | b |
    |---|---|
    | one two | abcdefghij |
    """


async def test_table_wider_than_the_document_with_its_cells_wrapped_is_cut_off_at_its_edge() -> None:
    assert await render(TABLE, 14) == dedent(
        """\
        ┌─────┬───────
        │ a   │ b
        ├─────┼───────
        │ one │ abcdef
        │ two │
        └─────┴───────"""
    )


async def test_table_scrolls_sideways_with_the_wheel() -> None:
    wheel = MouseScrolledRight(absolute=Position(x=3, y=1))

    assert await render(TABLE, 14, events=[wheel, wheel]) == dedent(
        """\
        ┌────────────┐
        │ b          │
        ├────────────┤
        │ abcdefghij │
        │            │
        └────────────┘"""
    )


async def test_table_grid_is_styled_inside_the_table_box() -> None:
    styles = MarkdownStyles(table=pad_left(2) | border_light | border_left, table_grid=pad_left(1))

    assert await render("| a |\n|---|\n| b |\n", 20, styles) == dedent(
        """\
        │   ┌───┐
        │   │ a │
        │   ├───┤
        │   │ b │
        │   └───┘"""
    )


def test_styles_are_merged_over_the_layout() -> None:
    document = markdown("a\n", MarkdownStyles(paragraph=text_wrap_none | pad_x(1)))

    (paragraph,) = document.children
    assert isinstance(paragraph, Text)
    assert paragraph.style == text_wrap_none | pad_x(1)


def test_markdown_document_is_memo() -> None:
    assert markdown_document("# a\n").memo is True


def test_markdown_document_renders_what_markdown_renders() -> None:
    source = "# a\n\nline\nbreak"
    styles = MarkdownStyles(block_gap=3)

    document = markdown_document(source, styles, keeps_line_breaks=True)

    assert document.func(*document.args, **document.kwargs) == markdown(source, styles, keeps_line_breaks=True)


async def test_a_list_item_wider_than_the_rest_of_the_document_widens_a_document_sized_to_its_content() -> None:
    source = """
        short

        - a list item wider than the paragraph
        """
    styles = MarkdownStyles(document=max_content_width | border | border_light, paragraph=text_wrap_none)

    assert (await render(source, 60, styles)).splitlines()[0] == "┌" + "─" * 38 + "┐"


@pytest.mark.parametrize(("keeps_line_breaks", "expected"), [(False, "one two"), (True, "one\ntwo")])
def test_a_line_break_in_a_paragraph_joins_its_lines_unless_line_breaks_are_kept(
    keeps_line_breaks: bool, expected: str
) -> None:
    (paragraph,) = markdown("one\ntwo", keeps_line_breaks=keeps_line_breaks).children

    assert isinstance(paragraph, Text)
    assert not isinstance(paragraph.content, str)
    assert "".join(chunk.content for chunk in paragraph.content) == expected


def shout(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk, ...]:
    return tuple(Chunk(content=chunk.content.upper(), style=chunk.style) for chunk in context.spans(node.children))


def boxed(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Div]:
    return (Div(style=col | border, children=BLOCK_RENDERERS[node.type](node, context)),)


def omitted(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[()]:
    return ()


@component
def badge(label: str) -> Text:  # pragma: never runs
    return Text(content=f"<{label}>")


def test_block_renderer_can_wrap_the_default_it_replaces() -> None:
    (plain,) = markdown("```python\na = 1\n```").children

    (drawn,) = markdown("```python\na = 1\n```", block_renderers={**BLOCK_RENDERERS, "fence": boxed}).children

    assert drawn == Div(style=col | border, children=(plain,))


@pytest.mark.parametrize("source", ["> # a", "- # a", "> [!NOTE]\n> # a", "b[^1]\n\n[^1]:\n    # a"])
def test_block_renderer_draws_blocks_inside_other_blocks(source: str) -> None:
    document = markdown(source, block_renderers={**BLOCK_RENDERERS, "heading": boxed})

    (box,) = (element for element in walk(document) if element.style == col | border)
    (heading,) = box.children
    assert isinstance(heading, Text)
    assert heading.style == DEFAULT_STYLES.heading_1


@pytest.mark.parametrize("source", ["*a*", "# *a*", "> **b *a***", "| *a* |\n|---|", "[*a*](/b)"])
def test_span_renderer_draws_spans_wherever_they_are(source: str) -> None:
    document = markdown(source, span_renderers={**SPAN_RENDERERS, "em": shout})

    contents = [
        chunk.content
        for element in walk(document)
        if isinstance(element, Text) and not isinstance(element.content, str)
        for chunk in element.content
    ]
    assert "A" in contents
    assert "a" not in contents


def test_span_renderer_is_given_the_style_of_the_text_around_it() -> None:
    (quote,) = markdown(
        "> **a `b`**", span_renderers={**SPAN_RENDERERS, "code_inline": SPAN_RENDERERS["text"]}
    ).children

    assert isinstance(quote, Div)
    (paragraph,) = quote.children
    around = DEFAULT_STYLES.block_quote_text | DEFAULT_STYLES.strong
    assert isinstance(paragraph, Text)
    assert [chunk for chunk in paragraph.content if isinstance(chunk, Chunk) and chunk.content] == [
        Chunk(content="a ", style=around),
        Chunk(content="b", style=around),
    ]


def test_context_counts_the_lists_around_a_block() -> None:
    depths = []

    def record(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[()]:
        depths.append(context.list_depth)
        return ()

    markdown("a\n\n- b\n  1. c\n", block_renderers={**BLOCK_RENDERERS, "paragraph": record})

    assert depths == [0, 1, 2]


def nothing(node: SyntaxTreeNode, context: MarkdownContext) -> None:
    return None


@pytest.mark.parametrize("leave_out", [omitted, nothing])
def test_renderer_that_returns_nothing_leaves_the_node_out(
    leave_out: Callable[[SyntaxTreeNode, MarkdownContext], tuple[()] | None],
) -> None:
    document = markdown(
        "a *b* c\n\n---\n",
        block_renderers={**BLOCK_RENDERERS, "hr": leave_out},
        span_renderers={**SPAN_RENDERERS, "em": leave_out},
    )

    (paragraph,) = document.children
    assert isinstance(paragraph, Text)
    assert paragraph.content == (Chunk(content="a "), Chunk(content=" c"))


def test_block_renderer_can_return_one_element() -> None:
    def level(node: SyntaxTreeNode, context: MarkdownContext) -> Text:
        return Text(content=node.tag)

    document = markdown("# a\n\n## b\n", block_renderers={**BLOCK_RENDERERS, "heading": level})

    assert document.children == (Text(content="h1"), Text(content="h2"))


def test_block_renderer_can_return_one_component() -> None:
    def titled(node: SyntaxTreeNode, context: MarkdownContext) -> Component:
        return badge(node.info)

    assert markdown("```one\n```", block_renderers={**BLOCK_RENDERERS, "fence": titled}).children == (badge("one"),)


def test_span_renderer_can_return_one_chunk() -> None:
    def quoted(node: SyntaxTreeNode, context: MarkdownContext) -> Chunk:
        return Chunk(content=f"'{node.content}'")

    (paragraph,) = markdown("a `b`", span_renderers={**SPAN_RENDERERS, "code_inline": quoted}).children

    assert isinstance(paragraph, Text)
    assert paragraph.content == (Chunk(content="a "), Chunk(content="'b'"))


def test_block_renderer_can_return_components() -> None:
    def badges(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Component, ...]:
        return tuple(badge(word) for word in node.content.split())

    assert markdown("```\none two\n```", block_renderers={**BLOCK_RENDERERS, "fence": badges}).children == (
        badge("one"),
        badge("two"),
    )


@pytest.mark.parametrize(
    ("source", "part", "count"),
    [
        ("- a\n- b\n", "list_item", 2),
        ("1. a\n2. b\n", "list_item", 2),
        ("|a|b|\n|-|-|\n|c|d|\n", "th", 2),
        ("|a|b|\n|-|-|\n|c|d|\n|e|f|\n", "td", 4),
        ("|a|b|\n|-|-|\n|c|d|\n|e|f|\n", "tr", 3),
        ("|a|b|\n|-|-|\n|c|d|\n|e|f|\n", "thead", 1),
        ("|a|b|\n|-|-|\n|c|d|\n|e|f|\n", "tbody", 1),
        ("> [!NOTE]\n> a\n", "alert_title", 1),
        ("a[^1]\n\n[^1]: b\n", "footnote", 1),
        ("a[^1]\n\n[^1]:\n    # b\n", "footnote_anchor", 1),
    ],
)
def test_block_renderer_draws_a_part_of_a_block(source: str, part: str, count: int) -> None:
    document = markdown(source, block_renderers={**BLOCK_RENDERERS, part: boxed})

    assert len([element for element in walk(document) if element.style == col | border]) == count


@pytest.mark.parametrize(
    ("source", "part", "expected"),
    [
        ("9. a\n10. b\n", "list_item", [(" 9.", 0, 1), ("10.", 0, 1)]),
        ("- a\n\n- b\n", "list_item", [("•", 3, 1), ("•", 3, 1)]),
        ("a[^1]\n\n[^1]: b\n", "footnote", [("[1]", 3, 0)]),
    ],
)
def test_context_has_an_items_marker_gap_and_depth(
    source: str, part: str, expected: list[tuple[str, int, int]]
) -> None:
    items = []

    def record(node: SyntaxTreeNode, context: MarkdownContext) -> None:
        items.append((context.marker, context.item_gap, context.list_depth))

    markdown(source, MarkdownStyles(block_gap=3), block_renderers={**BLOCK_RENDERERS, part: record})

    assert items == expected


def test_alert_title_renderer_is_given_a_title_style_with_the_kind_merged_in() -> None:
    seen = {}

    def record(node: SyntaxTreeNode, context: MarkdownContext) -> None:
        seen[node.type] = context.styles.alert_title

    markdown("> [!TIP]\n> a\n", block_renderers={**BLOCK_RENDERERS, "alert_title": record, "paragraph": record})

    assert seen == {
        "alert_title": DEFAULT_STYLES.alert_title | DEFAULT_STYLES.alert_tip,
        "paragraph": DEFAULT_STYLES.alert_title,
    }


def test_table_without_its_header_keeps_its_columns() -> None:
    document = markdown("|a|b|\n|-|-|\n|c|d|\n|e|f|\n", block_renderers={**BLOCK_RENDERERS, "thead": omitted})

    (scroller,) = document.children
    assert isinstance(scroller, Div)
    (grid,) = scroller.children
    assert isinstance(grid, Div)
    assert len(grid.children) == 4
    assert grid.style.layout.grid_template_columns == [waxy.AUTO] * 2


def test_context_changed_for_a_default_reaches_the_text_inside_it() -> None:
    def struck(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Component | AnyElement, ...]:
        return BLOCK_RENDERERS["list_item"](node, context.with_text(DEFAULT_STYLES.strikethrough))

    document = markdown("- a\n", block_renderers={**BLOCK_RENDERERS, "list_item": struck})

    assert Text(
        content=(Chunk(content="a", style=DEFAULT_STYLES.strikethrough),), style=DEFAULT_STYLES.paragraph
    ) in list(walk(document))


def test_renderers_take_the_place_of_all_the_defaults() -> None:
    with pytest.raises(
        LookupError, match="No renderer for Markdown node type 'paragraph': add one to `block_renderers`"
    ):
        markdown("a", block_renderers={"hr": omitted})
    with pytest.raises(LookupError, match="No renderer for Markdown node type 'text': add one to `span_renderers`"):
        markdown("a", span_renderers={"em": omitted})


def test_markdown_document_passes_on_its_renderers_and_parser() -> None:
    source = "# *a*\n\n$b$"
    parser = markdown_parser().disable("math_inline")

    document = markdown_document(
        source,
        block_renderers={**BLOCK_RENDERERS, "heading": boxed},
        span_renderers={**SPAN_RENDERERS, "em": shout},
        parser=parser,
    )

    assert document.func(*document.args, **document.kwargs) == markdown(
        source,
        block_renderers={**BLOCK_RENDERERS, "heading": boxed},
        span_renderers={**SPAN_RENDERERS, "em": shout},
        parser=parser,
    )
    assert document.func(*document.args, **document.kwargs) not in (
        markdown(source, span_renderers={**SPAN_RENDERERS, "em": shout}, parser=parser),
        markdown(source, block_renderers={**BLOCK_RENDERERS, "heading": boxed}, parser=parser),
        markdown(
            source,
            block_renderers={**BLOCK_RENDERERS, "heading": boxed},
            span_renderers={**SPAN_RENDERERS, "em": shout},
        ),
    )


def test_markdown_document_with_equal_renderers_is_equal() -> None:
    assert markdown_document("a", block_renderers={**BLOCK_RENDERERS, "hr": omitted}) == markdown_document(
        "a", block_renderers={**BLOCK_RENDERERS, "hr": omitted}
    )


def test_markdown_parser_returns_a_new_parser_each_time() -> None:
    markdown_parser().disable("math_inline")

    (paragraph,) = markdown("$a$", parser=markdown_parser()).children

    assert isinstance(paragraph, Text)
    assert paragraph.content == (Chunk(content="a", style=DEFAULT_STYLES.math_inline),)


@pytest.mark.parametrize(
    ("source", "math"),
    [
        ("a $b$ c", ["math_inline"]),
        ("a $ b $ c", []),
        ("a $5$6 c", []),
        ("a $$b$$ c", ["math_inline_double"]),
        ("$$\nb\n$$", ["math_block"]),
        ("$$\nb\n\nc\n$$", []),
    ],
)
def test_markdown_parser_parses_math_by_pandocs_rule(source: str, math: list[str]) -> None:
    document = SyntaxTreeNode(markdown_parser().parse(source))

    assert [node.type for node in document.walk() if node.type.startswith("math")] == math


def test_markdown_parser_parses_front_matter() -> None:
    document = SyntaxTreeNode(markdown_parser().parse("---\ntitle: a\n---\n"))

    assert [node.type for node in document.children] == ["front_matter"]


def test_plugin_block_is_drawn_by_its_renderer() -> None:
    def term(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Text]:
        return (Text(content=context.inline(node)),)

    def children(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Component | AnyElement, ...]:
        return context.blocks(node.children)

    document = markdown(
        "a\n: b\n",
        block_renderers={**BLOCK_RENDERERS, "dl": children, "dt": term, "dd": children},
        parser=markdown_parser().use(deflist_plugin),
    )

    assert document.children == (
        Text(content=(Chunk(content="a"),)),
        Text(content=(Chunk(content="b"),), style=DEFAULT_STYLES.paragraph),
    )


def test_plugin_block_without_a_renderer_raises() -> None:
    with pytest.raises(LookupError, match="No renderer for Markdown node type 'dl': add one to `block_renderers`"):
        markdown("a\n: b\n", parser=markdown_parser().use(deflist_plugin))


def test_plugin_span_without_a_renderer_raises() -> None:
    with pytest.raises(LookupError, match="No renderer for Markdown node type 'sup': add one to `span_renderers`"):
        markdown("a^2^", parser=markdown_parser().use(superscript_plugin))


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("*" * 5000 + "a" + "*" * 5000, "a"),
        ("~~a " * 2000 + "b~~" * 2000, "a " * 2000 + "b" * 2000),
        (">" * 19 + "*" * 5000 + "a" + "*" * 5000, "a"),
        ("![" + "*" * 5000 + "a" + "*" * 5000 + "](b)", "a"),
    ],
    ids=["strong", "strikethrough", "in-block-quotes", "in-an-image"],
)
def test_text_inside_thousands_of_nested_spans_is_kept(source: str, expected: str) -> None:
    (text,) = texts(source)

    assert not isinstance(text.content, str)
    assert "".join(chunk.content for chunk in text.content) == expected


@pytest.mark.parametrize(("levels", "kept"), [(3, 3), (4, 3), (6, 3)])
def test_spans_nest_as_deep_as_the_parser_nests_blocks(levels: int, kept: int) -> None:
    rendered = []

    def record(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk, ...]:
        rendered.append(node)
        return context.spans(node.children)

    parser = markdown_parser()
    parser.options["maxNesting"] = 3
    markers = "**" * levels

    markdown(f"{markers}a{markers} b", span_renderers={**SPAN_RENDERERS, "strong": record}, parser=parser)

    assert len(rendered) == kept


def test_spans_after_deeply_nested_ones_are_kept() -> None:
    parser = markdown_parser()
    parser.options["maxNesting"] = 3

    (paragraph,) = markdown("**" * 6 + "a" + "**" * 6 + " *b*", parser=parser).children

    assert isinstance(paragraph, Text)
    assert paragraph.content[-1] == Chunk(content="b", style=DEFAULT_STYLES.emphasis)


def test_spans_in_an_image_nest_as_deep_as_the_spans_around_it_leave_room_for() -> None:
    rendered = []

    def record(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk, ...]:
        rendered.append(node)
        return context.spans(node.children)

    parser = markdown_parser()
    parser.options["maxNesting"] = 3

    markdown(
        "**![" + "**" * 3 + "a" + "**" * 3 + "](b)**",
        span_renderers={**SPAN_RENDERERS, "strong": record},
        parser=parser,
    )

    assert len(rendered) == 3
