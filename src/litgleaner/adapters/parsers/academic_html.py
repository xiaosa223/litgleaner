from collections.abc import Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser

from litgleaner.adapters.parsers.structured_common import clean, structured_result
from litgleaner.domain.document import Block
from litgleaner.domain.errors import PermanentError
from litgleaner.ports.parser import ParseResult

_VOID = frozenset(
    [
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    ]
)
_IGNORED = frozenset({"nav", "script", "style", "header", "footer", "template"})
_HEADINGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})


@dataclass
class _Node:
    tag: str
    attrs: dict[str, str | None] = field(default_factory=dict)
    children: list["_Node | str"] = field(default_factory=list)

    def has(self, name: str) -> bool:
        return name in (self.attrs.get("class") or "").split()

    def walk(self) -> Iterator["_Node"]:
        yield self
        for child in self.children:
            if isinstance(child, _Node) and child.tag not in _IGNORED:
                yield from child.walk()


class _Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.root = _Node("")
        self.stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if len(self.stack) > 128:
            raise PermanentError("Academic HTML nesting is too deep")
        if tag in _HEADINGS | {"p", "div", "section", "figure", "table"}:
            self.handle_endtag("p")
        if tag in {"li", "tr", "td", "th"} and self.stack[-1].tag == tag:
            self.stack.pop()
        node = _Node(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in _VOID:
            self.stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data: str) -> None:
        self.stack[-1].children.append(data)


class HtmlAcademicParser:
    parser_id = "academic_html@v1"

    def parse_structured(
        self, content: bytes, source_sha256: str, pdf: bytes | None = None
    ) -> ParseResult:
        tree = _Tree()
        try:
            tree.feed(content.decode("utf-8-sig"))
            tree.close()
        except (ValueError, AssertionError) as error:
            raise PermanentError("Invalid academic HTML") from error
        article = next((node for node in tree.root.walk() if node.tag == "article"), tree.root)
        heading = next((node for node in article.walk() if node.has("ltx_title_document")), None)
        if heading is None:
            heading = next((node for node in article.walk() if node.tag == "h1"), None)
        if heading is None:
            heading = next((node for node in tree.root.walk() if node.tag == "title"), None)
        title = _text(heading) if heading is not None else ""
        return structured_result(
            self.parser_id, source_sha256, title or None, tuple(_blocks(article)), pdf
        )


def _math(node: _Node) -> str:
    return clean(node.attrs.get("alttext") or _text(node)).strip("$").strip()


def _display(node: _Node) -> bool:
    return node.tag == "math" and node.attrs.get("display") == "block"


def _inline(node: _Node) -> Iterator[str]:
    for child in node.children:
        if isinstance(child, str):
            yield child
        elif child.tag == "math":
            if math := _math(child):
                yield f"${math}$"
        elif child.tag not in _IGNORED:
            yield from _inline(child)
        if isinstance(child, _Node) and child.tag in {"br", "p", "div"}:
            yield " "


def _text(node: _Node) -> str:
    return clean("".join(_inline(node)))


def _caption(node: _Node) -> str | None:
    caption = next(
        (n for n in node.walk() if n.tag in {"caption", "figcaption"} or n.has("ltx_caption")), None
    )
    return (_text(caption) or None) if caption is not None else None


def _table(node: _Node) -> Block:
    rows = [
        " | ".join(
            _text(cell)
            for cell in row.children
            if isinstance(cell, _Node) and cell.tag in {"th", "td"}
        )
        for row in node.walk()
        if row.tag == "tr"
    ]
    return Block("table", "\n".join(rows), 0, caption=_caption(node))


def _paragraph(node: _Node) -> Iterator[Block]:
    parts: list[str] = []
    for child in node.children:
        if isinstance(child, str):
            parts.append(child)
        elif _display(child):
            if text := clean("".join(parts)):
                yield Block("text", text, 0)
            parts.clear()
            if math := _math(child):
                yield Block("equation", math, 0)
        elif child.tag == "math":
            if math := _math(child):
                parts.append(f"${math}$")
        elif child.tag not in _IGNORED:
            parts.extend(_inline(child) if child.tag != "br" else (" ",))
    if text := clean("".join(parts)):
        yield Block("text", text, 0)


def _blocks(node: _Node, references: bool = False) -> Iterator[Block]:
    if node.tag in _IGNORED or node.tag in {"head", "title"}:
        return
    if _display(node) or node.has("ltx_equation") or node.has("ltx_equationgroup"):
        yield from _equations(node)
    elif node.tag == "table" or node.has("ltx_table"):
        yield _table(node)
    elif node.tag == "figure" or node.has("ltx_figure"):
        yield Block("figure", "", 0, caption=_caption(node))
    elif node.has("ltx_bibitem") or (node.tag == "li" and references):
        if text := _text(node):
            yield Block("reference", text, 0)
    elif node.tag in _HEADINGS or node.has("ltx_title"):
        if text := _text(node):
            yield Block("heading", text, 0)
    elif node.tag == "p" or node.has("ltx_p"):
        yield from _paragraph(node)
    else:
        references |= node.has("ltx_bibliography") or node.attrs.get("role") == "doc-bibliography"
        for child in node.children:
            if isinstance(child, _Node):
                yield from _blocks(child, references)


def _equations(node: _Node) -> Iterator[Block]:
    for math_node in (n for n in node.walk() if n.tag == "math"):
        if math := _math(math_node):
            yield Block("equation", math, 0)
