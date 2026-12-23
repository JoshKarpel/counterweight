# Markdown

`markdown_document` renders a Markdown document as a component,
which goes anywhere a component does.
It handles [GitHub Flavored Markdown](https://github.github.com/gfm/),
and YAML front matter at the top of a document.

<!-- example: markdown_document.py:example -->

![A rendered Markdown document](../assets/markdown-document.svg)

- Links, bare URLs, and images are [hyperlinks](hyperlinks.md) to their destinations.
  An image is shown as its alt text, since a terminal can't show the image.
- Fenced code blocks are [highlighted](syntax-highlighting.md) as the language their info string names,
  or shown as written if it names none, or one Pygments doesn't know.
  Code blocks and tables too wide for the space they're given [scroll sideways](#wide-code-and-tables).
- Math, between `$`s within a line or `$$`s on lines of their own, is shown as written, since a terminal can't typeset it.
  A dollar sign starts math only by [Pandoc's rule](https://pandoc.org/MANUAL.html#math),
  with no space just inside it and no digit right after the closing one, so `$5 and $10` stays text.
- Raw HTML is shown as written.

GitHub's extensions to CommonMark draw like this:

<!-- example: markdown_document.py:github -->

![A rendered Markdown document using GitHub's extensions](../assets/markdown-github.svg)

- Front matter is shown dimmed and highlighted as YAML.
  Pass `MarkdownStyles(front_matter=display_none)` to hide it.
- A task list item's box takes the place of its bullet, or follows its number.
- An [alert](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax#alerts)
  is a block quote with a title, colored by its kind.
- Footnotes are numbered in the order they're referenced, and their definitions follow the rest of the document.

## Parsing

`markdown_document` is a [`memo`](../components/index.md#skipping-a-component-whose-arguments-didnt-change) component,
so it parses its document again only when its arguments change,
and keeps what it rendered while it stays mounted, freed when it unmounts.
A transcript that renders each message with one parses only the message that changed,
however many messages there are, as React apps wrap a Markdown component in `React.memo`.

The function it calls, `markdown`, returns the document's `Div` of elements, and parses the document each time it's called.
Call it to put the elements together with others yourself,
under [`use_memo`](../hooks/use_memo.md) in a component that renders often.

## Scrolling

A document is as tall as its content, so one longer than the space it's given runs past the bottom of it.
Put it in a [scroll container](../layout/scrolling.md), as a browser puts a page in a scrolling viewport,
with [`scroll_on_keys`](../input-handling/handlers.md#scrolling) and `scroll_on_wheel` to scroll it:

<!-- example: markdown_document.py:scrolling -->

=== "Before"

    ![The top of a rendered document in a bordered box](../assets/markdown-scrolling.svg)

=== "After PageDown"

    ![The document scrolled down a page](../assets/markdown-scrolling-paged.svg)

The [Markdown viewer](https://github.com/JoshKarpel/counterweight/blob/main/src/counterweight/examples/apps/markdown_viewer.py) example
puts a tree of a directory's Markdown files beside the one it's showing, each in a pane that scrolls,
and its sample documents show each kind of block and span:

![The viewer's tree of sample documents, beside the one about code blocks](../assets/markdown-viewer.svg)

## Wide code and tables

A code block with lines wider than the space it's given scrolls sideways rather than wrapping them,
as GitHub's styles give a `pre` `overflow: auto`.
`markdown` puts it in a box with `overflow_x_scroll`
and [`scroll_on_wheel`](../input-handling/handlers.md#scrolling), so the wheel scrolls it under the pointer:

<!-- example: markdown_document.py:wide -->

=== "Before"

    ![A code block cut off at the right edge](../assets/markdown-wide.svg)

=== "After four wheel notches to the right"

    ![The code block scrolled twelve columns to the right](../assets/markdown-wide-scrolled.svg)

A table scrolls the same way once its cells have wrapped as narrow as their words allow,
as GitHub's styles make a `table` a block with `overflow: auto`.
Only a sideways wheel scrolls them, such as a tilting wheel or a trackpad's sideways swipe,
or the wheel with Shift held, as in a browser.
An up or down notch without Shift over one passes on to the scroll container around the document,
so the document scrolls as it does anywhere else.
Some terminals keep Shift with the wheel for their own scrollback and never report it,
so there only a sideways wheel scrolls them.

Browsers also let Tab focus a scroll container with nothing focusable inside, and the arrow keys scroll it.
A code block here isn't focusable, since `markdown` returns elements, not components that could call
[`use_focus`](../hooks/use_focus.md), so only the wheel scrolls it,
unless a [renderer](#renderers) of yours draws it as a component that does.

To wrap long lines instead, pass `MarkdownStyles(code_block_text=text_wrap_stable)`.

## Line breaks

CommonMark joins the lines of a paragraph with a space, so a document's source can wrap wherever its author likes.
What people type into a chat is different: GitHub's comments and chat apps keep each line break they type.
Pass `keeps_line_breaks=True` to break the line wherever the source does,
as the [chat](https://github.com/JoshKarpel/counterweight/blob/main/src/counterweight/examples/apps/chat.py) example does for your messages.
Here the same message is rendered both ways:

<!-- example: markdown_document.py:line-breaks -->

![A three-line message joined into one paragraph on the left, and kept on three lines on the right](../assets/markdown-line-breaks.svg)

## Styles

`MarkdownStyles` holds a `Style` for each kind of block and a `CellStyle` for each kind of inline span.
A code block and a table are each a box around what they show:
`code_block` and `table` style the box, which scrolls, and `code_block_text` and `table_grid` what's inside it.
Pass the fields you want to change, and the rest keep their defaults.
A field you pass replaces its default whole, so merge over the default's value to change only part of it,
as this document does to recolor its heading, block quote and table without losing their bold, border or wrapping:

<!-- example: markdown_document.py:styles -->

![The document from the top of the page in amber, with no space between its blocks and its code on Monokai's background](../assets/markdown-styles.svg)

## Renderers

A style changes how a node looks, and a renderer what it is.
`block_renderers` and `span_renderers` map each type of node to the function that draws it.
They default to `BLOCK_RENDERERS` and `SPAN_RENDERERS`, and what you pass takes their place whole,
so merge the renderers you write over the defaults to keep the rest.
Here code blocks fold when their titles are clicked, and links show the host they go to:

<!-- example: markdown_renderers.py:example -->

=== "Before"

    ![A paragraph whose link is followed by its host, over a titled code block](../assets/markdown-renderers.svg)

=== "After a click on the title"

    ![The same document with only the code block's title showing](../assets/markdown-renderers-folded.svg)

A renderer is called with the node, a markdown-it
[`SyntaxTreeNode`](https://markdown-it-py.readthedocs.io/en/latest/api/markdown_it.tree.html), and a `MarkdownContext`.
A block's returns a component or an element, and a span's a `Chunk`,
since the text of a paragraph is one [`Text`](../elements/text.md).
Either can return a tuple of several, as `link_with_host` does, or `None` to leave the node out.

- The node has what the source said: `content` for a code block's code, `info` for its info string,
  `attrs["href"]` for a link's destination, `tag` for a heading's level, and `children` for the nodes inside it.
- The context has what the node inherits, and renders the nodes inside it with the document's renderers, yours included:
  `context.blocks(node.children)` for a block that holds blocks, such as a block quote,
  `context.inline(node)` for a block that holds text, such as a heading,
  and `context.spans(node.children)` for a span, such as emphasis.
  A terminal has no style sheet to cascade, so a span's chunks start from `context.text`, the style of the text around it,
  and `context.with_text(style)` is the context to render the nodes inside a styled one with.
- A renderer can call the default it replaces, as both do here.
  The keys of `BLOCK_RENDERERS` and `SPAN_RENDERERS` are the types you can replace.

A block's renderer can return a component, as `folding_fence` does, so a block can have state, focus, and effects of its own.

The parts of a list, table, alert, or the footnotes are nodes with renderers of their own.
Call a part's default with a changed context to change its text and leave its layout alone,
as this does to cross out finished tasks and color the highest camp:

<!-- example: markdown_renderers.py:parts -->

![A finished task crossed out, over a table whose highest elevation is red](../assets/markdown-parts.svg)

- A list item's bullet or number depends on the items around it, so its list passes it down as `context.marker`,
  padded to line up with the others, as a browser gives an `li` its `::marker`.
  Draw a `Text` of it beside `context.blocks(node.children)` to lay an item out yourself.
- A table's cells are all placed in one grid, so its rows (`tr`) and sections (`thead` and `tbody`)
  render as the cells in them. Return `None` for a row to leave it out, and one element for each cell (`th` and `td`),
  so the cells after it stay in their columns.

Define renderers at the top of a module.
A function made while rendering is a new one every time, so `markdown_document` would parse its document again on every render.

## More syntax

`markdown_parser` returns a new parser like the one documents are parsed with by default.
Add [mdit-py-plugins](https://mdit-py-plugins.readthedocs.io/)' plugins to it, or your own,
and give each type of node they make a renderer. This one adds definition lists:

<!-- example: markdown_renderers.py:syntax -->

![Two bold terms, each over its indented definition](../assets/markdown-syntax.svg)

A node with no renderer raises `LookupError` naming its type, rather than leaving part of the document out.

The same parser turns syntax off: `markdown_parser().disable(["math_inline", "math_block"])` leaves dollar signs alone.

## API

::: counterweight.markdown.markdown_document

::: counterweight.markdown.markdown

::: counterweight.markdown.MarkdownStyles

::: counterweight.markdown.BlockRenderer

::: counterweight.markdown.SpanRenderer

::: counterweight.markdown.MarkdownContext

::: counterweight.markdown.BLOCK_RENDERERS

::: counterweight.markdown.SPAN_RENDERERS

::: counterweight.markdown.markdown_parser
