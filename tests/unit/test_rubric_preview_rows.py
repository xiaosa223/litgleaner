from litgleaner.application.rubric_preview import changed_keys, tier_counts


def test_changed_keys_keep_new_top_dropped_top_and_any_rank_or_tier_change():
    before = ["a", "b", "c", "d", "e", "f", "g", "h"]
    after = ["b", "a", "c", "d", "f", "e", "g", "h"]
    tiers_before = dict.fromkeys(before, "digest")
    tiers_after = {**tiers_before, "h": "must_read"}
    keys = changed_keys(before, after, tiers_before, tiers_after, top=5)
    assert keys == ["b", "a", "c", "d", "f", "e", "h"]


def test_changed_keys_report_paper_pushed_out_of_top():
    before = ["a", "b", "c"]
    after = ["b", "c", "a"]
    tiers = dict.fromkeys(before, "digest")
    assert changed_keys(before, after, tiers, tiers, top=2) == ["b", "c", "a"]


def test_tier_counts_follow_rubric_tier_order_and_include_empty_tiers():
    counts = tier_counts(
        ["must_read", "digest", "drop"],
        {"a": "must_read", "b": "digest"},
        {"a": "must_read", "b": "must_read"},
    )
    assert counts == [
        {"tier": "must_read", "before": 1, "after": 2},
        {"tier": "digest", "before": 1, "after": 0},
        {"tier": "drop", "before": 0, "after": 0},
    ]
