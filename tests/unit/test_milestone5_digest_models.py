import pytest
from pydantic import ValidationError

from litgleaner.domain.routing import Route


def test_review_defaults_are_conservative():
    route = Route(id="weekly", topic="*", channel="me", schedule="weekly mon 09:00", kind="review")
    assert route.tiers == ("must_read",) and route.limit == 20
    assert route.backlog_threshold == 20 and route.backlog_scale == 0.5


@pytest.mark.parametrize(
    "changes",
    [
        {"backlog_threshold": -1},
        {"backlog_scale": 0},
        {"backlog_scale": -1},
        {"backlog_scale": 1.1},
        {"backlog_scale": float("nan")},
        {"backlog_scale": float("inf")},
        {"kind": "unknown"},
    ],
)
def test_invalid_backlog_policy_is_rejected(changes):
    with pytest.raises(ValidationError):
        Route(
            id="daily",
            topic="*",
            channel="me",
            schedule="daily 08:30",
            tiers=("must_read",),
            limit=5,
            **changes,
        )


@pytest.mark.parametrize("missing", ["tiers", "limit"])
def test_daily_routes_still_require_explicit_tiers_and_limit(missing):
    data = {
        "id": "daily",
        "topic": "*",
        "channel": "me",
        "schedule": "daily 08:30",
        "tiers": ("must_read",),
        "limit": 5,
    }
    del data[missing]
    with pytest.raises(ValidationError):
        Route.model_validate(data)
