"""
Markdown rendering: a Markdown document as a tree of elements, parsed by
[markdown-it-py](https://markdown-it-py.readthedocs.io/) as GitHub Flavored Markdown, with math and YAML front matter.

`markdown` is a pure function of the source and the styles, which parses the document each time it's called,
and `markdown_document` is a component that calls it, which parses the document again only when its arguments change.
"""

from __future__ import annotations

from collections.abc import Callable
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import replace
from typing import Literal

import waxy
from markdown_it import MarkdownIt
from markdown_it.token import Token
from markdown_it.tree import SyntaxTreeNode
from mdit_py_plugins.dollarmath import dollarmath_plugin
from mdit_py_plugins.gfm import gfm_plugin
from pygments.util import ClassNotFound

from counterweight.components import Component
from counterweight.components import component
from counterweight.elements import AnyElement
from counterweight.elements import Chunk
from counterweight.elements import Div
from counterweight.elements import Text
from counterweight.events import InputEvent
from counterweight.events import InputResponse
from counterweight.events import Receiver
from counterweight.handlers import scroll_on_wheel
from counterweight.highlighting import DEFAULT_CODE_THEME
from counterweight.highlighting import CodeTheme
from counterweight.highlighting import code_block
from counterweight.highlighting import code_style
from counterweight.styles import CellStyle
from counterweight.styles import Style
from counterweight.styles.utilities import border
from counterweight.styles.utilities import border_collapse
from counterweight.styles.utilities import border_color
from counterweight.styles.utilities import border_left
from counterweight.styles.utilities import border_light
from counterweight.styles.utilities import border_top
from counterweight.styles.utilities import col
from counterweight.styles.utilities import default
from counterweight.styles.utilities import display_grid
from counterweight.styles.utilities import fill
from counterweight.styles.utilities import gap_height
from counterweight.styles.utilities import gap_width
from counterweight.styles.utilities import grid_template_columns
from counterweight.styles.utilities import grow
from counterweight.styles.utilities import min_width
from counterweight.styles.utilities import overflow_x_scroll
from counterweight.styles.utilities import pad_left
from counterweight.styles.utilities import pad_x
from counterweight.styles.utilities import row
from counterweight.styles.utilities import text_bg
from counterweight.styles.utilities import text_bold
from counterweight.styles.utilities import text_color
from counterweight.styles.utilities import text_dim
from counterweight.styles.utilities import text_justify_center
from counterweight.styles.utilities import text_justify_left
from counterweight.styles.utilities import text_justify_right
from counterweight.styles.utilities import text_wrap_stable


def markdown_parser() -> MarkdownIt:
    """
    A new parser like the one [`markdown`][counterweight.markdown.markdown] uses by default,
    for GitHub Flavored Markdown, math and front matter,
    to add [plugins](https://mdit-py-plugins.readthedocs.io/) to or turn rules off in: `markdown_parser().use(plugin)`.

    It's a function because a `MarkdownIt` is mutable, so changing a shared one would change every document.
    """
    # Math is enabled here rather than by `gfm_plugin(dollarmath=True)`, whose defaults parse `$5 and $10` as math.
    # These options follow Pandoc's rule instead (no space just inside the dollars, no digit right after the closing
    # one), which keeps prices as text.
    return (
        MarkdownIt("commonmark")
        .use(gfm_plugin, front_matter=True)
        .use(dollarmath_plugin, allow_space=False, allow_digits=False, double_inline=True, allow_blank_lines=False)
    )


PARSER = markdown_parser()


@dataclass(frozen=True, slots=True, kw_only=True)
class MarkdownStyles:
    """
    How [`markdown`][counterweight.markdown.markdown] draws each kind of Markdown block and inline span.

    Each block becomes an element styled by its `Style` here, merged over the layout `markdown` gives it.
    Each inline span's `CellStyle` is merged over the text around it, so `***both***` is bold and italic.
    Pass the fields you want to change: `MarkdownStyles(paragraph=text_wrap_pretty)`.
    """

    document: Style = Style()
    """The `Div` holding the document's blocks."""
    block_gap: int = 1
    """Rows between blocks: in the document, a block quote, and a loose list and its items."""

    paragraph: Style = text_wrap_stable
    heading_1: Style = text_wrap_stable | text_bold | text_color("sky", 300)
    heading_2: Style = text_wrap_stable | text_bold | text_color("sky", 400)
    heading_3: Style = text_wrap_stable | text_bold | text_color("sky", 500)
    heading_4: Style = text_wrap_stable | text_bold
    heading_5: Style = text_wrap_stable | text_bold
    heading_6: Style = text_wrap_stable | text_bold | text_dim

    block_quote: Style = border_light | border_left | border_color("slate", 500) | pad_left(1)
    block_quote_text: CellStyle = CellStyle(italic=True) | text_color("slate", 400).text_style
    """Merged over the text of everything inside a block quote."""

    list_marker: Style = text_color("slate", 400)
    bullets: tuple[str, ...] = ("•", "◦", "▪")
    """The bullet for each depth of nested bullet lists, starting again from the first past the last."""
    unchecked_task: str = "☐"
    """The box of a task list item that isn't done, which takes the place of its bullet, or follows its number."""
    checked_task: str = "☑"
    """The box of a task list item that is done."""
    checked_task_marker: Style = text_color("emerald", 400)
    """Merged over `list_marker` for the box of a task list item that is done."""

    alert: Style = border_light | border_left | pad_left(1)
    """A GitHub alert (`> [!NOTE]`), which is a block quote with a title."""
    alert_title: Style = text_wrap_stable | text_bold
    alert_note: Style = border_color("blue", 400) | text_color("blue", 400)
    """
    Merged over `alert` for a `NOTE` alert, and over `alert_title` for its title,
    so its border color colors the alert's bar and its text color the title.
    """
    alert_tip: Style = border_color("green", 400) | text_color("green", 400)
    """Merged over `alert` and `alert_title` for a `TIP` alert, like `alert_note`."""
    alert_important: Style = border_color("violet", 400) | text_color("violet", 400)
    """Merged over `alert` and `alert_title` for an `IMPORTANT` alert, like `alert_note`."""
    alert_warning: Style = border_color("amber", 400) | text_color("amber", 400)
    """Merged over `alert` and `alert_title` for a `WARNING` alert, like `alert_note`."""
    alert_caution: Style = border_color("red", 400) | text_color("red", 400)
    """Merged over `alert` and `alert_title` for a `CAUTION` alert, like `alert_note`."""

    code_block: Style = pad_x(1)
    """
    The box around a code block, merged over the code theme's background
    (from [`code_style`][counterweight.highlighting.code_style])
    and a layout that scrolls the block sideways with the wheel when a line is wider than the box.
    """
    code_block_text: Style = default
    """
    The `Text` of a code block's lines, inside `code_block`, merged over the code theme's background and text color.
    Pass `text_wrap_stable` to wrap long lines instead of scrolling them.
    """
    code_theme: CodeTheme = DEFAULT_CODE_THEME
    """The theme fenced code blocks are highlighted with, when their info string names a language Pygments knows."""
    front_matter: Style = default
    """
    Merged over `code_block` for the document's YAML front matter, which is highlighted as YAML.
    Pass `display_none` to hide it.
    """
    front_matter_text: Style = text_dim
    """Merged over `code_block_text` for the front matter's text."""

    thematic_break: Style = border_light | border_top | border_color("slate", 600)
    math_block: Style = text_wrap_stable | text_justify_center | text_color("violet", 300)
    """Display math, between `$$` lines, which is shown as written, since a terminal can't typeset it."""
    math_label: Style = text_color("slate", 400)
    """The label of display math written `$$...$$ (label)`, shown as `(label)` to its right."""
    html_block: Style = text_dim
    """Raw HTML blocks, which are shown as written."""

    table: Style = default
    """
    The box around a table, merged over a layout that scrolls the table sideways with the wheel
    when it's wider than the box with its cells wrapped as narrow as their words allow.
    """
    table_grid: Style = default
    """The grid of the table's cells, inside `table`, which is only as wide as its cells need."""
    table_cell: Style = border_light | border | border_color("slate", 600)
    """The `Div` around each cell's text, which draws its border."""
    table_cell_text: Style = pad_x(1) | text_wrap_stable
    table_header: Style = text_bold
    """Merged over `table_cell_text` for the header row's cells."""

    emphasis: CellStyle = CellStyle(italic=True)
    strong: CellStyle = text_bold.text_style
    strikethrough: CellStyle = CellStyle(strikethrough=True)
    code_inline: CellStyle = text_color("rose", 300).text_style | text_bg("slate", 800).text_style
    math_inline: CellStyle = text_color("violet", 300).text_style
    """Math within a line, between `$`s or `$$`s, which is shown as written."""
    link: CellStyle = CellStyle(underline=True) | text_color("sky", 300).text_style
    """Merged under the `CellStyle(link=...)` that makes a link's text a hyperlink to its destination."""
    image: CellStyle = CellStyle(italic=True) | text_color("sky", 300).text_style
    """An image's alt text, which links to the image, since a terminal can't show it."""

    footnote_ref: CellStyle = text_color("sky", 300).text_style
    """A footnote's number, `[1]`, where it's referenced and beside its definition."""
    footnotes: Style = border_light | border_top | border_color("slate", 600)
    """The footnotes' definitions, which follow the rest of the document, numbered in the order they're referenced."""


@dataclass(frozen=True, slots=True, kw_only=True)
class MarkdownContext:
    """
    What a Markdown renderer draws a node with: the styles, what it inherits from the nodes around it,
    and the methods that render the nodes inside it, with whichever renderers the document was given.
    """

    styles: MarkdownStyles
    text: CellStyle = CellStyle()
    """
    The style of the text around the node, such as a block quote's, which a span's own style is merged over.
    A renderer that makes its own `Chunk`s starts from it.
    """
    list_depth: int = 0
    """How many lists the node is inside, which picks a bullet list's bullet."""
    marker: str = ""
    """
    What marks the list item or footnote the node is, or is inside: a bullet, a number (`9.`), or a footnote's `[1]`,
    padded on the left to line up with its siblings'.
    It depends on those siblings, so the renderer of the whole list sets it, with `dataclasses.replace`.
    """
    item_gap: int = 0
    """Rows between the blocks of that list item or footnote, which is none in a tight list."""
    block_renderers: Mapping[str, BlockRenderer]
    """The document's renderer for each type of block."""
    span_renderers: Mapping[str, SpanRenderer]
    """The document's renderer for each type of inline span."""

    def with_text(self, style: CellStyle) -> MarkdownContext:
        """This context with `style` merged over its `text`, to render the nodes inside a styled one with."""
        return replace(self, text=self.text | style)

    def blocks(self, nodes: Iterable[SyntaxTreeNode]) -> tuple[Component | AnyElement, ...]:
        """
        What `nodes`, a sequence of blocks such as a block quote's `children`, render as.

        It raises `LookupError` for a type of block the document has no renderer for.
        """
        return tuple(
            element
            for node in nodes
            for element in as_tuple(renderer_for(node, self.block_renderers, "block_renderers")(node, self))
        )

    def spans(self, nodes: Iterable[SyntaxTreeNode]) -> tuple[Chunk, ...]:
        """
        The chunks that `nodes`, a sequence of inline spans such as a link's `children`, render as.

        It raises `LookupError` for a type of span the document has no renderer for.
        """
        return tuple(
            chunk
            for node in nodes
            for chunk in as_tuple(renderer_for(node, self.span_renderers, "span_renderers")(node, self))
        )

    def inline(self, node: SyntaxTreeNode) -> tuple[Chunk, ...]:
        """
        The chunks of the text of `node`, a block that holds text rather than blocks,
        such as a paragraph, a heading, or a table cell.
        """
        # The last paragraph of a footnote also holds `footnote_anchor`s beside its inline content:
        # links back to the footnote's references, which a terminal can't follow.
        # They have no children, so they add no chunks.
        return tuple(chunk for child in node.children for chunk in self.spans(child.children))


type BlockRenderer = Callable[
    [SyntaxTreeNode, MarkdownContext],
    Component | AnyElement | tuple[Component | AnyElement, ...] | None,
]
"""
Draws one type of Markdown block: a function of the block's
[`SyntaxTreeNode`](https://markdown-it-py.readthedocs.io/en/latest/api/markdown_it.tree.html)
and its [`MarkdownContext`][counterweight.markdown.MarkdownContext]
that returns the component or element to put in its place, a tuple of several, or `None` to leave it out.
"""

type SpanRenderer = Callable[[SyntaxTreeNode, MarkdownContext], Chunk | tuple[Chunk, ...] | None]
"""
Draws one type of inline Markdown span, like a [`BlockRenderer`][counterweight.markdown.BlockRenderer],
but returns the [`Chunk`][counterweight.elements.Chunk] to put in its place in the text around it,
a tuple of several, or `None` to leave it out.
"""


def as_tuple[T: Component | AnyElement | Chunk](rendered: T | tuple[T, ...] | None) -> tuple[T, ...]:
    """What a renderer returned as the items it stands for, so a renderer of one item needn't wrap it."""
    if rendered is None:
        return ()
    if isinstance(rendered, tuple):
        return rendered
    return (rendered,)


def renderer_for[R](node: SyntaxTreeNode, renderers: Mapping[str, R], parameter: str) -> R:
    """The renderer for `node`'s type, or a `LookupError` that says which `parameter` of `markdown` is missing it."""
    try:
        return renderers[node.type]
    except KeyError:
        raise LookupError(f"No renderer for Markdown node type {node.type!r}: add one to `{parameter}`") from None


def paragraph(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Text]:
    return (Text(content=context.inline(node), style=context.styles.paragraph),)


def heading(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Text]:
    return (Text(content=context.inline(node), style=heading_style(context.styles, node.tag)),)


def heading_style(styles: MarkdownStyles, tag: str) -> Style:
    match tag:
        case "h1":
            return styles.heading_1
        case "h2":
            return styles.heading_2
        case "h3":
            return styles.heading_3
        case "h4":
            return styles.heading_4
        case "h5":
            return styles.heading_5
        case _:
            return styles.heading_6


def block_quote(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Div]:
    styles = context.styles
    return (
        Div(
            style=col | gap_height(styles.block_gap) | styles.block_quote,
            children=context.with_text(styles.block_quote_text).blocks(node.children),
        ),
    )


def fence(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Div]:
    """A code block, highlighted if its info string starts with a language Pygments knows."""
    styles = context.styles
    code = node.content.removesuffix("\n")
    info = node.info.split(maxsplit=1)
    language = info[0] if info else "text"
    try:
        text = code_block(code, language, theme=styles.code_theme, style=styles.code_block_text)
    except ClassNotFound:
        text = code_block(code, "text", theme=styles.code_theme, style=styles.code_block_text)
    return (scrolling_box(code_style(styles.code_theme) | styles.code_block, text),)


def front_matter(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Div]:
    styles = context.styles
    return (
        scrolling_box(
            code_style(styles.code_theme) | styles.code_block | styles.front_matter,
            code_block(
                node.content,
                "yaml",
                theme=styles.code_theme,
                style=styles.code_block_text | styles.front_matter_text,
            ),
        ),
    )


def thematic_break(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Div]:
    return (Div(style=context.styles.thematic_break),)


def math_block(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Text]:
    return (Text(content=node.content.strip("\n"), style=context.styles.math_block),)


def labeled_math_block(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Div]:
    return (
        Div(
            style=row | gap_width(1),
            children=(
                Text(content=node.content.strip("\n"), style=fill(1) | context.styles.math_block),
                Text(content=f"({node.info})", style=context.styles.math_label),
            ),
        ),
    )


def html_block(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Text]:
    return (Text(content=node.content.removesuffix("\n"), style=context.styles.html_block),)


def scrolling_box(style: Style, child: Div | Text) -> Div:
    """
    `child` in a box that scrolls sideways with the wheel when it's wider than the box,
    as GitHub's styles scroll a code block or a table with `overflow: auto`.

    Only its horizontal overflow scrolls, so its automatic minimum height is still `child`'s,
    and it isn't squeezed shorter than its lines in a column too short for the document.
    """
    return Div(style=row | overflow_x_scroll | style, on_input=scroll_on_wheel_if_scrollable, children=(child,))


SCROLL_ON_WHEEL = scroll_on_wheel()


def scroll_on_wheel_if_scrollable(event: InputEvent, receiver: Receiver) -> InputResponse:
    """
    `scroll_on_wheel`, or nothing on a box whose style turned its scrolling off,
    on which `scroll_on_wheel` would raise `ValueError`.
    """
    return None if receiver.scroll is None else SCROLL_ON_WHEEL(event, receiver)


def alert(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Div]:
    """
    A GitHub alert: its title, then its blocks, beside a bar colored for its kind.

    Only the alert's node says its kind, so its title is given an `alert_title` style with the kind's merged in.
    """
    title, *body = node.children
    styles = context.styles
    kind = alert_style(styles, node.meta["kind"])
    title_context = replace(context, styles=replace(styles, alert_title=styles.alert_title | kind))
    return (
        Div(
            style=col | styles.alert | kind,
            children=(
                *title_context.blocks((title,)),
                Div(style=col | gap_height(styles.block_gap), children=context.blocks(body)),
            ),
        ),
    )


def alert_title(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Text]:
    return (Text(content=context.inline(node), style=context.styles.alert_title),)


def alert_style(styles: MarkdownStyles, kind: str) -> Style:
    match kind:
        case "NOTE":
            return styles.alert_note
        case "TIP":
            return styles.alert_tip
        case "IMPORTANT":
            return styles.alert_important
        case "WARNING":
            return styles.alert_warning
        case _:
            return styles.alert_caution


def list_block(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Div]:
    """
    A list, which gives each of its items a marker and the gap between the item's blocks.

    A list is loose, with a blank line between its items, when any of its paragraphs are separated by one,
    which markdown-it records by not hiding its items' paragraphs.
    """
    items = node.children
    styles = context.styles
    if node.type == "ordered_list":
        start = int(node.attrs.get("start", 1))
        markers = right_aligned([f"{n}." for n in range(start, start + len(items))])
    else:
        markers = [styles.bullets[context.list_depth % len(styles.bullets)]] * len(items)

    is_loose = any(not child.hidden for item in items for child in item.children if child.type == "paragraph")
    gap = styles.block_gap if is_loose else 0
    item_context = replace(context, list_depth=context.list_depth + 1, item_gap=gap)
    return (Div(style=col | gap_height(gap), children=marked_blocks(items, markers, item_context)),)


def list_item(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Div]:
    """A list item's blocks beside its marker, and its box if it's a task, which takes the place of a bullet."""
    styles = context.styles
    marker = Text(content=context.marker, style=styles.list_marker)
    checked = node.meta.get("checked")
    if checked is None:
        return (beside((marker,), node, context),)

    box = (
        Text(content=styles.checked_task, style=styles.list_marker | styles.checked_task_marker)
        if checked
        else Text(content=styles.unchecked_task, style=styles.list_marker)
    )
    # An ordered list's item has the number it was written with as its `info`, and a bullet list's has none.
    return (beside((marker, box) if node.info else (box,), node, context),)


def footnotes(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Div]:
    """The footnotes' definitions, each marked with the number its references show."""
    markers = right_aligned([footnote_number(footnote) for footnote in node.children])
    footnote_context = replace(context, item_gap=context.styles.block_gap)
    return (
        Div(
            style=col | context.styles.footnotes,
            children=marked_blocks(node.children, markers, footnote_context),
        ),
    )


def footnote(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Div]:
    number = Text(content=(Chunk(content=context.marker, style=context.styles.footnote_ref),))
    return (beside((number,), node, context),)


def footnote_anchor(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[()]:
    """
    Nothing, for a link back to a footnote's reference, which a terminal can't follow.

    It's a block of its own only in a footnote that doesn't end in a paragraph,
    and otherwise in that paragraph, where `MarkdownContext.inline` leaves it out.
    """
    return ()


def footnote_number(node: SyntaxTreeNode) -> str:
    """A footnote's number, counting from one in the order the footnotes are first referenced."""
    return f"[{node.meta['id'] + 1}]"


def right_aligned(markers: list[str]) -> list[str]:
    width = max(len(marker) for marker in markers)
    return [marker.rjust(width) for marker in markers]


def marked_blocks(
    nodes: Sequence[SyntaxTreeNode], markers: Sequence[str], context: MarkdownContext
) -> tuple[Component | AnyElement, ...]:
    """What `nodes`, a list's items or the footnotes, render as, each given the marker beside it in `markers`."""
    return tuple(
        element
        for node, marker in zip(nodes, markers, strict=True)
        for element in replace(context, marker=marker).blocks((node,))
    )


def beside(markers: tuple[Text, ...], node: SyntaxTreeNode, context: MarkdownContext) -> Div:
    """The blocks in `node`, a list item or a footnote, in a column beside `markers`."""
    return Div(
        style=row | gap_width(1),
        children=(
            *markers,
            Div(
                style=col | gap_height(context.item_gap) | grow(1) | min_width(0),
                children=context.blocks(node.children),
            ),
        ),
    )


def table(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Div]:
    """
    A table, as a grid of bordered cells whose borders collapse into each other, with a column for each cell of its first row.

    The grid places the cells itself, so its sections and rows render as the cells in them, with no box of their own.
    """
    styles = context.styles
    columns = len(node.children[0].children[0].children)
    grid = Div(
        style=display_grid | grid_template_columns(*[waxy.AUTO] * columns) | border_collapse | styles.table_grid,
        children=context.blocks(node.children),
    )
    return (scrolling_box(styles.table, grid),)


def contents(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Component | AnyElement, ...]:
    """The blocks in `node` with no box around them, as CSS's `display: contents` draws an element."""
    return context.blocks(node.children)


def table_cell(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Div]:
    styles = context.styles
    # The border is on a Div around the Text, not on the Text itself,
    # because a grid row is too short for a wrapped Text with both a border and padding.
    return (
        Div(
            style=col | styles.table_cell,
            children=(
                Text(
                    content=context.inline(node),
                    style=styles.table_cell_text
                    | (styles.table_header if node.type == "th" else None)
                    | JUSTIFY[cell_alignment(node)],
                ),
            ),
        ),
    )


type Alignment = Literal["left", "center", "right"]

JUSTIFY: dict[Alignment, Style] = {
    "left": text_justify_left,
    "center": text_justify_center,
    "right": text_justify_right,
}


def cell_alignment(cell: SyntaxTreeNode) -> Alignment:
    """A table cell's alignment, from the `text-align` that markdown-it puts in its `style` attribute."""
    match cell.attrs.get("style"):
        case "text-align:center":
            return "center"
        case "text-align:right":
            return "right"
        case _:
            return "left"


def as_written(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk]:
    """Plain text, or raw HTML, shown as the text it is."""
    return (Chunk(content=node.content, style=context.text),)


def soft_break(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk]:
    return (Chunk(content=" ", style=context.text),)


def hard_break(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk]:
    return (Chunk(content="\n", style=context.text),)


def math_inline(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk]:
    return (Chunk(content=node.content, style=context.text | context.styles.math_inline),)


def code_inline(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk]:
    return (Chunk(content=node.content, style=context.text | context.styles.code_inline),)


def emphasis(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk, ...]:
    return context.with_text(context.styles.emphasis).spans(node.children)


def strong(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk, ...]:
    return context.with_text(context.styles.strong).spans(node.children)


def strikethrough(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk, ...]:
    return context.with_text(context.styles.strikethrough).spans(node.children)


def link(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk, ...]:
    if is_in_image(node):
        return context.spans(node.children)
    return context.with_text(context.styles.link | CellStyle(link=str(node.attrs["href"]) or None)).spans(node.children)


def image(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk, ...]:
    return context.with_text(context.styles.image | CellStyle(link=str(node.attrs["src"]) or None)).spans(node.children)


def footnote_ref(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk]:
    return (Chunk(content=footnote_number(node), style=context.text | context.styles.footnote_ref),)


def is_in_image(node: SyntaxTreeNode) -> bool:
    """
    Whether `node` is part of an image's description, whose text links to the image,
    so a link in it, written out or a bare URL, is drawn as the rest of the description is.
    """
    return node.parent is not None and (node.parent.type == "image" or is_in_image(node.parent))


BLOCK_RENDERERS: Mapping[str, Callable[[SyntaxTreeNode, MarkdownContext], tuple[Component | AnyElement, ...]]] = (
    frozendict(
        {
            "alert": alert,
            "alert_title": alert_title,
            "blockquote": block_quote,
            "bullet_list": list_block,
            "code_block": fence,
            "fence": fence,
            "footnote": footnote,
            "footnote_anchor": footnote_anchor,
            "footnote_block": footnotes,
            "front_matter": front_matter,
            "heading": heading,
            "hr": thematic_break,
            "html_block": html_block,
            "list_item": list_item,
            "math_block": math_block,
            "math_block_label": labeled_math_block,
            "ordered_list": list_block,
            "paragraph": paragraph,
            "table": table,
            "tbody": contents,
            "td": table_cell,
            "th": table_cell,
            "thead": contents,
            "tr": contents,
        }
    )
)
"""
The default renderer for each type of block, by the name markdown-it gives the type.
Merge your own over them to pass to [`markdown`][counterweight.markdown.markdown]: `{**BLOCK_RENDERERS, "fence": fence}`.
A renderer of your own can call the one it replaces for the nodes it doesn't draw itself.
Each of these returns a tuple, so yours can unpack what it returns beside items of its own.

A `fence` is a code block between backticks, and a `code_block` one made by indenting it.
The parts of a block have renderers too, which the renderer of the whole calls through its context:

- A `bullet_list` or `ordered_list` has `list_item`s, each given its `marker`.
- A `table` has a `thead` and a `tbody` of `tr`s, whose `th`s and `td`s are the cells of one grid,
  so a cell's renderer returns one element, to keep the cells after it in their columns.
- An `alert` has an `alert_title`, given an `alert_title` style with the alert's kind merged in.
- The `footnote_block` has `footnote`s, each given its `marker`.
  A `footnote_anchor`, the link back to a footnote's reference, is drawn as nothing.
"""

SPAN_RENDERERS: Mapping[str, Callable[[SyntaxTreeNode, MarkdownContext], tuple[Chunk, ...]]] = frozendict(
    {
        "code_inline": code_inline,
        "em": emphasis,
        "footnote_ref": footnote_ref,
        "hardbreak": hard_break,
        "html_inline": as_written,
        "image": image,
        "link": link,
        "math_inline": math_inline,
        "math_inline_double": math_inline,
        "s": strikethrough,
        "softbreak": soft_break,
        "strong": strong,
        "text": as_written,
    }
)
"""
The default renderer for each type of inline span, by the name markdown-it gives the type,
like [`BLOCK_RENDERERS`][counterweight.markdown.BLOCK_RENDERERS].
"""


def without_deep_spans(tokens: Iterable[Token], max_depth: int, depth: int = 0) -> list[Token]:
    """
    `tokens`, a run of inline content, without the tags of the spans nested more than `max_depth` deep,
    whose text stays, as part of the span around it.

    markdown-it stops nesting blocks, links and images at its `maxNesting` option, but not emphasis,
    so a long run of `*`s around a word nests past Python's recursion limit.
    """
    kept: list[Token] = []
    for token in tokens:
        if token.nesting == 1:
            depth += 1
        if token.nesting == 0 or depth <= max_depth:
            kept.append(token)
        if token.nesting == -1:
            depth -= 1
        if token.children:
            token.children = without_deep_spans(token.children, max_depth, depth)
    return kept


def markdown(
    source: str,
    styles: MarkdownStyles = MarkdownStyles(),
    keeps_line_breaks: bool = False,
    *,
    block_renderers: Mapping[str, BlockRenderer] = BLOCK_RENDERERS,
    span_renderers: Mapping[str, SpanRenderer] = SPAN_RENDERERS,
    parser: MarkdownIt = PARSER,
) -> Div:
    """
    `source`, a Markdown document, as a `Div` of its blocks, drawn with `styles`.

    Links, bare URLs, and images are [hyperlinks][counterweight.styles.CellStyle] to their destinations.
    Fenced code blocks are highlighted as the language their info string names,
    or shown as written if it names none or one [Pygments](https://pygments.org/) doesn't know.
    Code blocks and tables wider than the space they're given scroll sideways with the wheel.
    Math and raw HTML are shown as written, too.

    It parses `source` each time it's called. In a component that renders often, use `markdown_document`,
    or call it under [`use_memo`][counterweight.hooks.use_memo].

    Parameters:
        keeps_line_breaks: Whether a line break inside a paragraph breaks the line where it's drawn,
            as GitHub's comments and chat apps draw what people type,
            rather than joining the lines with a space, as CommonMark does.
        block_renderers: What draws each type of block, by the name markdown-it gives the type.
            It's every one the document has, not only yours, so merge yours over the defaults:
            `{**BLOCK_RENDERERS, "fence": fence}`.
            Rendering a type of node it has no renderer for raises `LookupError`.
        span_renderers: What draws each type of inline span, like `block_renderers`,
            with its defaults in [`SPAN_RENDERERS`][counterweight.markdown.SPAN_RENDERERS].
        parser: What parses `source`: a [`markdown_parser`][counterweight.markdown.markdown_parser]
            with plugins added or rules turned off.
            Each type of node its plugins make needs a renderer.
    """
    tokens = parser.parse(source)
    for token in tokens:
        if token.children:
            token.children = without_deep_spans(token.children, parser.options.maxNesting)
            if keeps_line_breaks:
                for child in token.children:
                    if child.type == "softbreak":
                        child.type = "hardbreak"
    context = MarkdownContext(
        styles=styles,
        block_renderers=block_renderers,
        span_renderers=span_renderers,
    )
    return Div(
        style=col | gap_height(styles.block_gap) | styles.document,
        children=context.blocks(SyntaxTreeNode(tokens).children),
    )


@component(memo=True)
def markdown_document(
    source: str,
    styles: MarkdownStyles = MarkdownStyles(),
    keeps_line_breaks: bool = False,
    *,
    block_renderers: Mapping[str, BlockRenderer] = BLOCK_RENDERERS,
    span_renderers: Mapping[str, SpanRenderer] = SPAN_RENDERERS,
    parser: MarkdownIt = PARSER,
) -> Div:
    """
    `source`, a Markdown document, rendered as [`markdown`][counterweight.markdown.markdown] renders it, by a component
    that keeps what it rendered while it stays mounted, and parses the document again only when its arguments change,
    as a [`memo`][counterweight.components.component] component does.

    What it keeps is one document per mounted component, freed when the component unmounts,
    so a transcript of many messages, or one streaming in, parses only the message that changed.

    Functions and parsers are equal only to themselves, so define renderers and make the parser at the top of a module:
    one made while rendering is a changed argument every time.
    """
    return markdown(
        source,
        styles,
        keeps_line_breaks,
        block_renderers=block_renderers,
        span_renderers=span_renderers,
        parser=parser,
    )


__all__ = [
    "BLOCK_RENDERERS",
    "SPAN_RENDERERS",
    "BlockRenderer",
    "MarkdownContext",
    "MarkdownStyles",
    "SpanRenderer",
    "markdown",
    "markdown_document",
    "markdown_parser",
]
