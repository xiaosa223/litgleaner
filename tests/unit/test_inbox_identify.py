"""添加论文时认出标识符（第 12.8 节）：只做格式识别，元数据由信号源给出。"""

import pytest

from litgleaner.domain.inbox import Identified, identify, pdf_identifiers


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("10.1145/2939672.2939778", Identified("doi", "10.1145/2939672.2939778")),
        ("https://doi.org/10.1145/2939672.2939778.", Identified("doi", "10.1145/2939672.2939778")),
        ("doi: 10.48550/arXiv.1706.03762", Identified("doi", "10.48550/arxiv.1706.03762")),
        ("10.1000/a(b)", Identified("doi", "10.1000/a(b)")),
        ("(doi:10.1000/a(b)).", Identified("doi", "10.1000/a(b)")),
        ("1706.03762", Identified("arxiv", "1706.03762")),
        ("arXiv:1706.03762v7", Identified("arxiv", "1706.03762")),
        ("https://arxiv.org/pdf/1706.03762v7", Identified("arxiv", "1706.03762")),
        ("https://example.org/paper", Identified("url", "https://example.org/paper")),
    ],
)
def test_identify(text: str, expected: Identified):
    assert identify(text) == expected


@pytest.mark.parametrize("text", ["", "   ", "attention is all you need", "javascript:alert(1)"])
def test_identify_rejects_other_text(text: str):
    assert identify(text) is None


def test_find_identifier_in_first_page_prefers_doi():
    page = "Proceedings ... DOI: 10.1109/TPWRS.2020.1234567\narXiv:2001.00001"
    assert pdf_identifiers(page) == (Identified("doi", "10.1109/tpwrs.2020.1234567"),)


def test_find_identifier_reads_arxiv_stamp():
    page = "Attention Is All You Need\n...\narXiv:1706.03762v7 [cs.CL] 2 Aug 2023"
    assert pdf_identifiers(page) == (Identified("arxiv", "1706.03762"),)


def test_find_identifier_ignores_reference_list_dois():
    # 参考文献里的 DOI 不是这篇论文的：只看首页正文前段
    page = "Title\nAbstract text\n" + "x" * 5000 + "\n[1] doi:10.1000/other"
    assert pdf_identifiers(page) == ()


def test_official_arxiv_margin_stamp_found_anywhere_on_first_page():
    # pdf 文字层常把竖排页边戳放在首页文字最后，超过前 3000 字
    page = "Title\n" + "body text " * 600 + "\narXiv:1602.04938v3  [cs.LG]  9 Aug 2016"
    assert pdf_identifiers(page) == (Identified("arxiv", "1602.04938"),)


def test_loose_arxiv_mentions_beyond_head_are_ignored():
    page = "Title\n" + "body text " * 600 + "\n[3] Someone. arXiv preprint arXiv:1705.07874, 2017."
    assert pdf_identifiers(page) == ()


def test_doi_link_line_in_first_page_footer_found_beyond_head():
    # Elsevier 等出版社把本文 DOI 链接单独一行印在首页底部脚注，文字层排在 3000 字之后
    page = (
        "Expert Systems With Applications 213 (2023) 119073\nTitle\n"
        + "abstract text " * 350
        + "\r\nyang.wang@uts.edu.au (Y. Wang).\r\nhttps://doi.org/10.1016/j.eswa.2022.119073\r\n"
        + "Received 18 July 2022"
    )
    assert pdf_identifiers(page) == (Identified("doi", "10.1016/j.eswa.2022.119073"),)


def test_doi_line_after_references_heading_is_ignored():
    page = "Title\n" + "body text " * 600 + "\nReferences\nhttps://doi.org/10.1000/other\n"
    assert pdf_identifiers(page) == ()


@pytest.mark.parametrize(
    "page",
    [
        "Short paper\nReferences\nhttps://doi.org/10.1000/other",
        "Short paper\n5. References\nhttps://doi.org/10.1000/other",
        "Short paper\n[1] https://doi.org/10.1000/other",
        "Short paper\nDiscusses prior work (10.1000/other) in the abstract.",
        "Short paper\nWe use the method described in https://doi.org/10.1000/other",
    ],
)
def test_unreliable_first_page_doi_is_ignored(page):
    assert pdf_identifiers(page) == ()


def test_conflicting_first_page_dois_are_returned_for_manual_review():
    page = "Short paper\nDOI: 10.1000/a\nDOI: 10.1000/b"
    assert pdf_identifiers(page) == (Identified("doi", "10.1000/a"), Identified("doi", "10.1000/b"))


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Digital Object Identifier 10.1109/TNSRE.2022.3230250", "10.1109/tnsre.2022.3230250"),
        ("Sensors 2026, 26, 4045 https://doi.org/10.3390/s26134045", "10.3390/s26134045"),
    ],
)
def test_labelled_doi_at_line_end_found_beyond_head(line: str, expected: str):
    # IEEE 首页脚注的“Digital Object Identifier”、MDPI 页脚“刊名 年, 卷, 号 链接”
    page = "Title\n" + "body text " * 600 + f"\n{line}\nmore body"
    assert pdf_identifiers(page) == (Identified("doi", expected),)
