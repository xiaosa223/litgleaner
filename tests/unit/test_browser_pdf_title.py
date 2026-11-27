import pytest

from litgleaner.application import inbox
from litgleaner.application.inbox import _check_browser_pdf
from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.identity import unwrap_line_hyphens
from litgleaner.domain.inbox import Identified, PdfMetadata

DOI = Identified("doi", "10.1000/x")


def test_short_title_alone_is_not_enough_to_accept_a_pdf_without_identifier():
    metadata = PdfMetadata(first_page="Introduction. Deep learning is everywhere.")
    with pytest.raises(InvalidRequest, match="标题太短"):
        _check_browser_pdf(metadata, DOI, "Introduction")


def test_cjk_title_counts_each_character_as_more_distinctive():
    title = "脑电基础模型跨任务泛化"
    _check_browser_pdf(PdfMetadata(first_page=title), DOI, title)


def test_long_title_on_first_page_accepts_a_pdf_without_identifier():
    title = "Coupled Noise-Aware UAV Fault Diagnosis"
    _check_browser_pdf(PdfMetadata(first_page=title + "\nAuthors"), DOI, title)


def test_browser_title_key_receives_page_with_wrapped_words_joined(monkeypatch):
    title = "Coupled Noise-Aware UAV Fault Diagnosis"
    first_page = "Coupled Noise-Aware UAV Fault Diag- \r\n nosis\nAuthors"
    normalized_inputs = []
    original_title_key = inbox.title_key

    def record_title_key(text: str) -> str:
        normalized_inputs.append(text)
        return original_title_key(text)

    monkeypatch.setattr(inbox, "title_key", record_title_key)
    _check_browser_pdf(PdfMetadata(first_page=first_page), DOI, title)
    assert normalized_inputs == [title, title + "\nAuthors"]


def test_unwrap_line_hyphens_preserves_inline_hyphens_and_other_line_breaks():
    assert (
        unwrap_line_hyphens("Noise-aware UAV2-\nA\n本文-\n标题") == "Noise-aware UAV2A\n本文-\n标题"
    )
