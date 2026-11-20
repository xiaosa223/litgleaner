"""读写统一文档，并给 LLM 准备论文内容。"""

import hashlib
import re
from typing import cast

from litgleaner.application.codec import compress, compress_json, decompress_json
from litgleaner.application.context import AppContext
from litgleaner.domain.chunker import ChunkedDocument, chunk_document
from litgleaner.domain.document import NormalizedDocument
from litgleaner.domain.evidence import select_chunks
from litgleaner.domain.paper import Paper
from litgleaner.ports.fulltext import FullText, StructuredFormat, StructuredText
from litgleaner.ports.parser import StructuredParser
from litgleaner.ports.store import Artifact, FullTextState

_UNSAFE = re.compile(r"[^a-zA-Z0-9_-]")


def _document_prefix(sha256: str) -> str:
    return f"doc/{sha256[:2]}/{sha256[2:4]}/{sha256}."


def parser_slug(parser_id: str) -> str:
    return _UNSAFE.sub("_", parser_id)


def document_key(sha256: str, parser_id: str) -> str:
    return f"{_document_prefix(sha256)}{parser_slug(parser_id)}.json.zst"


def document_parser_slug(doc_key: str) -> str:
    """文档地址里的解析器标识（已转成文件名安全的写法）。"""
    return doc_key.removesuffix(".json.zst").rsplit("/", 1)[-1].split(".", 1)[-1]


def pdf_key(sha256: str) -> str:
    return f"pdf/{sha256[:2]}/{sha256[2:4]}/{sha256}.pdf"


def structured_key(sha256: str, source_format: str) -> str:
    return f"source/{sha256[:2]}/{sha256[2:4]}/{sha256}.{source_format}"


def save_input(ctx: AppContext, found: FullText | StructuredText) -> Artifact:
    sha256 = hashlib.sha256(found.content).hexdigest()
    kind: str
    if isinstance(found, StructuredText):
        kind, key = found.format, structured_key(sha256, found.format)
    else:
        kind, key = "pdf", pdf_key(sha256)
    ctx.blobs.put(key, found.content)
    return Artifact(sha256, kind, key, len(found.content), found.provider, found.license_basis)


def structured_parser(ctx: AppContext, state: FullTextState) -> StructuredParser | None:
    source_format = state.source_format
    if state.source_sha256 and source_format in {"html", "jats_xml"}:
        return ctx.structured_parsers.get(cast(StructuredFormat, source_format))
    return None


def parse_job_key(ctx: AppContext, state: FullTextState) -> str | None:
    parser = structured_parser(ctx, state)
    if parser is not None:
        pdf = f":{state.pdf_sha256}:{ctx.parser.parser_id}" if state.pdf_sha256 else ""
        return f"parse:{state.paper_id}:{state.source_sha256}:{parser.parser_id}{pdf}"
    if state.pdf_sha256:
        return f"parse:{state.paper_id}:{state.pdf_sha256}:{ctx.parser.parser_id}"
    return None


def _input_digest(source: str, alignment_sha256: str | None) -> str:
    if alignment_sha256 is None:
        return source
    return hashlib.sha256(f"{source}:{alignment_sha256}".encode()).hexdigest()


def document_digest(document: NormalizedDocument, alignment_sha256: str | None) -> str:
    return _input_digest(document.source_pdf_sha256, alignment_sha256)


def document_source_format(state: FullTextState | None) -> str | None:
    if state is None or not state.doc_key or not state.source_sha256:
        return None
    digest = _input_digest(state.source_sha256, state.pdf_sha256)
    prefixes = (_document_prefix(digest), _document_prefix(state.source_sha256))
    return state.source_format if state.doc_key.startswith(prefixes) else None


def save_document(
    ctx: AppContext, document: NormalizedDocument, *, alignment_sha256: str | None = None
) -> tuple[str, bytes]:
    key = document_key(document_digest(document, alignment_sha256), document.parser_id)
    payload = compress_json(document.to_dict())
    ctx.blobs.put(key, payload)
    return key, payload


def save_parser_raw(
    ctx: AppContext,
    document: NormalizedDocument,
    raw: bytes | None,
    *,
    alignment_sha256: str | None = None,
) -> tuple[str, int] | None:
    """解析器原始输出压缩保存，按保留策略短期留存，用于排查解析问题。"""
    if raw is None:
        return None
    sha256 = document_digest(document, alignment_sha256)
    safe = parser_slug(document.parser_id)
    key = f"parser_raw/{sha256[:2]}/{sha256[2:4]}/{sha256}.{safe}.zst"
    payload = compress(raw)
    ctx.blobs.put(key, payload)
    return key, len(payload)


def load_document(ctx: AppContext, doc_key: str) -> NormalizedDocument:
    try:
        document = NormalizedDocument.from_dict(decompress_json(ctx.blobs.get(doc_key)))
    except (KeyError, TypeError) as error:
        raise ValueError("文档归档结构损坏") from error
    if any(not isinstance(b.text, str) or not isinstance(b.page, int) for b in document.blocks):
        raise ValueError("文档归档的文字或页码无效")
    return document


def load_chunks(ctx: AppContext, doc_key: str) -> ChunkedDocument:
    return chunk_document(load_document(ctx, doc_key), ctx.settings.chunker)


def full_text_of(chunked: ChunkedDocument) -> str:
    return "\n".join(chunk.text for chunk in chunked.chunks)


def paper_header(paper: Paper) -> str:
    return f"Title: {paper.title}\nAbstract: {paper.abstract or '（无摘要）'}"


def paper_text(ctx: AppContext, paper: Paper, chunked: ChunkedDocument | None) -> str:
    """元数据加按优先级筛选的正文，控制总 token。"""
    if chunked is None:
        return paper_header(paper)
    picked = select_chunks(chunked.chunks, ctx.settings.assess_token_budget)
    body = "\n\n".join(
        f"[p.{chunk.page_start + 1} {chunk.section_type}]\n{chunk.text}" for chunk in picked
    )
    return f"{paper_header(paper)}\n\n{body}"
