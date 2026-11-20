import pytest

from litgleaner.application.inbox import _check_browser_pdf
from litgleaner.domain.errors import InvalidRequest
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
