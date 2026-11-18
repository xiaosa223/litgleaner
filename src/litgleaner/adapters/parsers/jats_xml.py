import xml.etree.ElementTree as ET
from collections.abc import Iterator

from litgleaner.adapters.parsers.structured_common import clean, structured_result
from litgleaner.domain.document import Block
from litgleaner.domain.errors import PermanentError
from litgleaner.ports.parser import ParseResult


class JatsXmlParser:
    parser_id = "jats_xml@v1"

    def parse_structured(
        self, content: bytes, source_sha256: str, pdf: bytes | None = None
    ) -> ParseResult:
        try:
            root = ET.fromstring(content)
            for node in root.iter():
                node.tag = node.tag.rsplit("}", 1)[-1]
            article = root if root.tag == "article" else root.find("article")
            if article is None:
                raise PermanentError("JATS XML has no article")
            meta = article.find("front/article-meta")
            title = _text(meta.find("title-group/article-title")) if meta is not None else ""
            blocks = tuple(_article_blocks(article, meta))
        except (ET.ParseError, LookupError, ValueError, RecursionError) as error:
            raise PermanentError("Invalid JATS XML") from error
        return structured_result(self.parser_id, source_sha256, title or None, blocks, pdf)


def _article_blocks(article: ET.Element, meta: ET.Element | None) -> Iterator[Block]:
    if meta is not None:
        for abstract in meta.findall("abstract"):
            paragraphs = list(_blocks(abstract, skip_title=True))
            if not paragraphs and (text := clean(abstract.text or "")):
                paragraphs.append(Block("text", text, 0))
            if paragraphs:
                yield Block("heading", "Abstract", 0)
                yield from paragraphs
    if (body := article.find("body")) is not None:
        yield from _blocks(body)
    if (back := article.find("back")) is not None:
        for ref_list in back.iter("ref-list"):
            for ref in ref_list.findall("ref"):
                if text := _text(ref):
                    yield Block("reference", text, 0)


def _blocks(node: ET.Element, *, skip_title: bool = False) -> Iterator[Block]:
    for child in node:
        tag = child.tag
        if tag == "title":
            if not skip_title and (text := _text(child)):
                yield Block("heading", text, 0)
        elif tag == "p":
            yield from _paragraph(child)
        elif tag in {"disp-formula", "tex-math"}:
            if text := _formula(child):
                yield Block("equation", text, 0)
        elif tag in {"table-wrap", "fig"}:
            yield _float(child)
        elif tag != "ref-list":
            yield from _blocks(child, skip_title=skip_title)


def _paragraph(node: ET.Element) -> Iterator[Block]:
    parts = [node.text or ""]
    for child in node:
        if child.tag in {"disp-formula", "tex-math", "table-wrap", "fig"}:
            if text := clean("".join(parts)):
                yield Block("text", text, 0)
            parts.clear()
            if child.tag in {"table-wrap", "fig"}:
                yield _float(child)
            elif text := _formula(child):
                yield Block("equation", text, 0)
        elif child.tag == "inline-formula":
            if math := _formula(child):
                parts.append(f"${math}$")
        else:
            parts.extend(child.itertext())
        parts.append(child.tail or "")
    if text := clean("".join(parts)):
        yield Block("text", text, 0)


def _text(node: ET.Element | None) -> str:
    return clean("".join(node.itertext())) if node is not None else ""


def _formula(node: ET.Element) -> str:
    tex = node if node.tag == "tex-math" else next(node.iter("tex-math"), None)
    if tex is not None:
        return _text(tex).removeprefix("$").removesuffix("$").strip("$").strip()
    math = next(node.iter("math"), None)
    return _text(math if math is not None else node)


def _float(node: ET.Element) -> Block:
    caption = _text(node.find("caption")) or None
    if node.tag == "fig":
        return Block("figure", "", 0, caption=caption)
    rows = [
        " | ".join(_text(cell) for cell in row if cell.tag in {"td", "th"})
        for row in node.iter("tr")
    ]
    return Block("table", "\n".join(rows), 0, caption=caption)
