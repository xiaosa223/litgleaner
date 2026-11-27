import pytest
from tests.helpers.pdf import make_pdf

from litgleaner.infra.publisher_profiles import (
    PUBLISHER_PROFILES,
    institution_aliases,
    publisher_profile,
)
from litgleaner.infra.publisher_router import (
    build_pdf_candidates,
    is_purchase_control,
    is_supplementary_url,
    verify_downloaded_pdf,
)

DOI = "10.1109/test.123"
TITLE = "A Study of Spectral Signal Analysis"


def test_profile_coverage_and_fallback():
    assert len({item.name for item in PUBLISHER_PROFILES}) == 25
    assert publisher_profile("10.1080/one").name == "taylor-francis"
    assert publisher_profile("10.1117/one").name == "spie"
    assert publisher_profile("10.1177/one").name == "sage"
    assert publisher_profile("10.1115/one").name == "asme"
    assert publisher_profile("10.1234/one").name == "generic"
    assert institution_aliases("Tsinghua University | THU", "THU") == ("Tsinghua University", "THU")


def test_pdf_candidates_prioritize_discovered_urls_and_filter_attachments():
    article = "https://ieeexplore.ieee.org/document/123"
    pdf = "https://ieeexplore.ieee.org/stampPDF/getPDF.jsp?tp=&arnumber=123"
    assert build_pdf_candidates(
        publisher_profile(DOI),
        DOI,
        source_url=article,
        discovered_urls=(
            pdf,
            pdf,
            "https://example.org/supplement.pdf",
            "javascript:alert(1)",
            "https://example.org/purchase/pdf",
        ),
    ) == (pdf, "https://ieeexplore.ieee.org/stamp/stamp.jsp?tp=&arnumber=123")
    assert is_supplementary_url("https://example.org/41467_MOESM2_ESM.pdf")
    assert is_purchase_control("Buy Article PDF")


@pytest.mark.parametrize(
    ("pages", "expected"),
    [
        ([[f"https://doi.org/{DOI.upper()}"]], True),
        ([["A Study of Spectral Sig-", "nal Analysis"]], True),
        ([["Different title"], ["References", f"[1] {DOI} {TITLE}"]], False),
        ([["Plain Language Summary", DOI, TITLE]], False),
        ([["Electronic Supporting Information", DOI]], False),
        ([["Different title", f"doi:{DOI}0"]], False),
    ],
)
def test_downloaded_pdf_is_verified_against_article_identity(pages, expected):
    assert verify_downloaded_pdf(make_pdf(pages), DOI, TITLE) is expected


def test_invalid_pdf_is_rejected():
    assert not verify_downloaded_pdf(b"<html>", DOI, TITLE)
    assert not verify_downloaded_pdf(b"%PDF-broken", DOI, TITLE)
