"""
Rich text: Markdown renderers

Markdown whose code blocks fold, whose links show where they go, whose finished tasks are crossed out,
and which has definition lists, all drawn by the app.
"""

import asyncio
import sys
from urllib.parse import urlsplit

from markdown_it.tree import SyntaxTreeNode
from mdit_py_plugins.deflist import deflist_plugin

from counterweight import app
from counterweight.components import Component
from counterweight.components import component
from counterweight.elements import AnyElement
from counterweight.elements import Chunk
from counterweight.elements import Div
from counterweight.elements import Text
from counterweight.handlers import on_click
from counterweight.hooks import toggle
from counterweight.hooks import use_state
from counterweight.markdown import BLOCK_RENDERERS
from counterweight.markdown import SPAN_RENDERERS
from counterweight.markdown import MarkdownContext
from counterweight.markdown import markdown_document
from counterweight.markdown import markdown_parser
from counterweight.styles import CellStyle
from counterweight.styles.utilities import *

# --8<-- [start:example]

ROUTE = """\
Plan with the [route map](https://www.example.com/k2/abruzzi).

```python
camps = [6050, 6700, 7300, 7750]
climb = camps[-1] - camps[0]
```
"""


@component
def folding(title: str, content: tuple[Component | AnyElement, ...]) -> Div:
    is_open, set_is_open = use_state(True)

    def fold() -> None:
        set_is_open(toggle)

    return Div(
        style=col,
        children=(
            Text(
                content=f"{'▾' if is_open else '▸'} {title}",
                style=text_color("slate", 400),
                on_input=on_click(fold),
            ),
            *(content if is_open else ()),
        ),
    )


def folding_fence(node: SyntaxTreeNode, context: MarkdownContext) -> Component:
    return folding(node.info or "text", BLOCK_RENDERERS["fence"](node, context))


def link_with_host(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Chunk, ...]:
    host = urlsplit(str(node.attrs["href"])).hostname
    return (
        *SPAN_RENDERERS["link"](node, context),
        Chunk(content=f" ({host})", style=context.text | text_color("slate", 500).text_style),
    )


@component
def root() -> Div:
    return Div(
        style=col | pad_x(1),
        children=(
            markdown_document(
                ROUTE,
                block_renderers={**BLOCK_RENDERERS, "fence": folding_fence},
                span_renderers={**SPAN_RENDERERS, "link": link_with_host},
            ),
        ),
    )


# --8<-- [end:example]

# --8<-- [start:parts]

CLIMB = """\
- [x] Fix ropes to camp 2
- [ ] Carry oxygen to camp 4

| Camp | Meters |
|------|-------:|
| 2    |   6700 |
| 4    |   7750 |
"""


def task(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Component | AnyElement, ...]:
    is_done = node.meta.get("checked", False)
    return BLOCK_RENDERERS["list_item"](node, context.with_text(CellStyle(strikethrough=is_done)))


def cell(node: SyntaxTreeNode, context: MarkdownContext) -> tuple[Component | AnyElement, ...]:
    text = "".join(chunk.content for chunk in context.inline(node))
    is_high = text.isdigit() and int(text) > 7500
    return BLOCK_RENDERERS["td"](node, context.with_text(text_color("red", 400).text_style) if is_high else context)


@component
def plan() -> Div:
    return Div(
        style=col | pad_x(1),
        children=(markdown_document(CLIMB, block_renderers={**BLOCK_RENDERERS, "list_item": task, "td": cell}),),
    )


# --8<-- [end:parts]

# --8<-- [start:syntax]

GLOSSARY = """\
Serac
: A tower of ice that can fall *without warning*.

Bergschrund
: The crack where a glacier pulls away from the ice above it.
"""

PARSER = markdown_parser().use(deflist_plugin)


def definition_list(node: SyntaxTreeNode, context: MarkdownContext) -> Div:
    return Div(style=col, children=context.blocks(node.children))


def term(node: SyntaxTreeNode, context: MarkdownContext) -> Text:
    return Text(content=context.inline(node), style=text_bold | text_color("teal", 300))


def definition(node: SyntaxTreeNode, context: MarkdownContext) -> Div:
    return Div(style=col | pad_left(2), children=context.blocks(node.children))


@component
def definitions() -> Div:
    return Div(
        style=col | pad_x(1),
        children=(
            markdown_document(
                GLOSSARY,
                block_renderers={**BLOCK_RENDERERS, "dl": definition_list, "dt": term, "dd": definition},
                parser=PARSER,
            ),
        ),
    )


# --8<-- [end:syntax]


ROOTS = (root, plan, definitions)

# --8<-- [start:scenes]

from counterweight.events import MouseDown
from counterweight.events import MouseUp
from counterweight.examples.scenes import Still
from counterweight.geometry import Position

TITLE = Position(3, 2)

STILLS = [
    Still("markdown-renderers", root(), (50, 5)),
    Still(
        "markdown-renderers-folded",
        root(),
        (50, 5),
        steps=[MouseDown(absolute=TITLE, button=1), MouseUp(absolute=TITLE, button=1)],
    ),
    Still("markdown-parts", plan(), (50, 10)),
    Still("markdown-syntax", definitions(), (50, 6)),
]

# --8<-- [end:scenes]


if __name__ == "__main__":
    roots = {root.__name__: root for root in ROOTS}
    asyncio.run(app(roots[sys.argv[1]]() if len(sys.argv) > 1 else ROOTS[0]()))
