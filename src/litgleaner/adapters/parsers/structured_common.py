from collections.abc import Sequence

from litgleaner.adapters.parsers.pdf_align import align_blocks_to_pdf
from litgleaner.domain.document import DOCUMENT_SCHEMA_VERSION, Block, NormalizedDocument
from litgleaner.domain.errors import PermanentError
from litgleaner.ports.parser import ParseResult


def clean(text: str) -> str:
    return " ".join(text.split())


def structured_result(
    parser_id: str,
    source_sha256: str,
    title: str | None,
    blocks: Sequence[Block],
    pdf: bytes | None,
) -> ParseResult:
    if not any(block.text or block.caption for block in blocks):
        raise PermanentError(f"{parser_id}: structured fulltext has no readable blocks")
    return ParseResult(
        NormalizedDocument(
            DOCUMENT_SCHEMA_VERSION,
            source_sha256,
            parser_id,
            title,
            align_blocks_to_pdf(blocks, pdf),
            (),
            "ok",
        ),
        raw=None,
    )
