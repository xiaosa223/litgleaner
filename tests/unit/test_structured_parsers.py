import pytest
from tests.helpers.pdf import make_pdf

from litgleaner.adapters.parsers.academic_html import HtmlAcademicParser
from litgleaner.adapters.parsers.jats_xml import JatsXmlParser
from litgleaner.adapters.parsers.pdf_align import align_blocks_to_pdf
from litgleaner.domain.document import Block, body_start
from litgleaner.domain.errors import PermanentError


def test_academic_html_preserves_structure_and_skips_chrome():
    content = b"""<html><head><title>Browser title</title></head><body><article>
    <nav><p>Ignore navigation</p></nav><h1 class="ltx_title ltx_title_document">Paper</h1>
    <div class="ltx_title">Abstract</div><div class="ltx_p">A <em>method</em> for
    <math alttext="x^2"><mi>ignored</mi></math>.</div>
    <p>Before <math display="block" alttext="y = x"/> after.</p>
    <figure class="ltx_table"><table><tr><th>A</th><td>1</td></tr></table>
    <figcaption>Results</figcaption></figure><figure><figcaption>Diagram</figcaption></figure>
    <ol class="ltx_bibliography"><li>First reference</li></ol>
    <footer><p>Ignore footer</p></footer></article></body></html>"""
    document = HtmlAcademicParser().parse_structured(content, "digest").document
    assert document.title == "Paper" and document.parser_id == "academic_html@v1"
    assert document.blocks == (
        Block("heading", "Paper", 0),
        Block("heading", "Abstract", 0),
        Block("text", "A method for $x^2$.", 0),
        Block("text", "Before", 0),
        Block("equation", "y = x", 0),
        Block("text", "after.", 0),
        Block("table", "A | 1", 0, caption="Results"),
        Block("figure", "", 0, caption="Diagram"),
        Block("reference", "First reference", 0),
    )


def test_jats_preserves_sections_mixed_content_and_references():
    xml = b"""<article xmlns="urn:jats"><front><article-meta><title-group>
    <article-title>A <italic>paper</italic></article-title></title-group>
    <abstract><sec><title>Background</title><p>Summary.</p></sec></abstract>
    </article-meta></front><body><sec><title>Methods</title><sec><title>Setup</title>
    <p>Before <disp-formula><tex-math><![CDATA[$x^2$]]></tex-math></disp-formula> after.</p>
    <table-wrap><caption><p>Results</p></caption><table><tr><td>42</td></tr></table></table-wrap>
    <fig><caption><p>Diagram</p></caption></fig></sec></sec></body>
    <back><ref-list><ref><mixed-citation>A reference.</mixed-citation></ref></ref-list></back>
    </article>"""
    document = JatsXmlParser().parse_structured(xml, "digest").document
    assert document.title == "A paper" and document.parser_id == "jats_xml@v1"
    assert body_start(document.blocks) == 0
    assert document.blocks == (
        Block("heading", "Abstract", 0),
        Block("text", "Summary.", 0),
        Block("heading", "Methods", 0),
        Block("heading", "Setup", 0),
        Block("text", "Before", 0),
        Block("equation", "x^2", 0),
        Block("text", "after.", 0),
        Block("table", "42", 0, caption="Results"),
        Block("figure", "", 0, caption="Diagram"),
        Block("reference", "A reference.", 0),
    )


@pytest.mark.parametrize(
    ("parser", "content"),
    [
        (HtmlAcademicParser(), b"<html><nav><p>Only chrome</p></nav></html>"),
        (HtmlAcademicParser(), b"\xff"),
        (JatsXmlParser(), b"<article><body/>"),
        (JatsXmlParser(), b"<article><body/></article>"),
    ],
)
def test_empty_or_invalid_markup_is_permanent(parser, content):
    with pytest.raises(PermanentError):
        parser.parse_structured(content, "digest")


def test_pdf_alignment_follows_pages_and_interpolates_without_false_boxes():
    pdf = make_pdf([["First line", "continues here."], ["Unrelated"], ["Last match"]])
    blocks = (
        Block("text", "First line continues here.", 0),
        Block("equation", "x^2", 0),
        Block("text", "Last match", 0),
        Block("text", "Missing", 0),
    )
    aligned = align_blocks_to_pdf(blocks, pdf)
    assert [block.page for block in aligned] == [0, 1, 2, 2]
    for index in (0, 2):
        box = aligned[index].bbox
        assert box and all(0 <= coordinate <= 1000 for coordinate in box)
    assert aligned[1].bbox is None and aligned[3].bbox is None
    assert align_blocks_to_pdf(blocks, None) == align_blocks_to_pdf(blocks, b"bad PDF") == blocks
