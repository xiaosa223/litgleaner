import json

from tests.contracts.test_feishu import view

from litgleaner.adapters.feishu.card import MAX_CARD_BYTES, FeishuCardRenderer
from litgleaner.domain.digest import ReviewDigest, ReviewStatement


def test_long_review_statement_never_truncates_validated_paper_references():
    statement = ReviewStatement("经核验的研究进展" * 60, ("paper-left", "paper-right"))
    rendered = FeishuCardRenderer().render(
        view(
            kind="review",
            review=ReviewDigest(
                statements=(statement,),
                pushed_count=2,
            ),
        )
    )
    assert len(rendered.body.encode()) <= MAX_CARD_BYTES
    assert "paper-left" in rendered.body and "paper-right" in rendered.body
    assert "经核验的研究进展" in rendered.body
    assert json.loads(rendered.body)["schema"] == "2.0"


def test_oversized_review_citations_remove_whole_statement_not_just_references():
    refs = tuple(f"paper-{index:04d}" for index in range(4000))
    marker = "不可脱离引用单独展示的陈述"
    rendered = FeishuCardRenderer().render(
        view(
            kind="review",
            review=ReviewDigest(
                statements=(ReviewStatement(marker, refs),),
            ),
        )
    )
    assert len(rendered.body.encode()) <= MAX_CARD_BYTES
    assert marker not in rendered.body
    assert "请在阅读器查看" in rendered.body
