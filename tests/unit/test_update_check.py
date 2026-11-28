from datetime import UTC, datetime, timedelta

import httpx
import pytest
import yaml

from litgleaner.infra.update_check import UpdateCheck, _semver

RELEASE = {
    "tag_name": "v0.2.0",
    "html_url": "https://github.com/xiaosa223/litgleaner/releases/tag/v0.2.0",
}


def test_disabled_default_persistence_cache_refresh_and_expiry(tmp_path):
    calls = []
    now = [datetime(2026, 11, 28, tzinfo=UTC)]

    def handle(request):
        calls.append(request)
        assert request.extensions["timeout"]["read"] == 3.0
        return httpx.Response(200, json=RELEASE)

    checker = UpdateCheck(
        tmp_path,
        transport=httpx.MockTransport(handle),
        clock=lambda: now[0],
        current_version="0.1.0",
    )
    assert checker.view(refresh=True).check_enabled is False
    assert not calls
    view = checker.save(True)
    assert view.update_available and view.latest_version == "v0.2.0"
    assert view.checked_at == now[0].isoformat()
    assert checker.view() == view
    assert len(calls) == 1
    checker.view(refresh=True)
    now[0] += timedelta(hours=24)
    checker.view()
    assert len(calls) == 3
    saved = yaml.safe_load((tmp_path / "app.local.yaml").read_text())
    assert saved == {"update_check": {"enabled": True}}
    checker.save(False)
    checker.view(refresh=True)
    assert len(calls) == 3


@pytest.mark.parametrize(
    "release",
    [
        {},
        [],
        {**RELEASE, "tag_name": "v0.2.0-rc1"},
        {**RELEASE, "html_url": "javascript:alert(1)"},
        {**RELEASE, "prerelease": True},
    ],
)
def test_malformed_or_untrusted_release_is_safe(tmp_path, release):
    checker = UpdateCheck(
        tmp_path, transport=httpx.MockTransport(lambda _: httpx.Response(200, json=release))
    )
    view = checker.save(True)
    assert view.error and not view.update_available and view.release_url is None


def test_network_failure_is_reported_without_crashing(tmp_path):
    def failure(request):
        raise httpx.ReadTimeout("offline", request=request)

    checker = UpdateCheck(tmp_path, transport=httpx.MockTransport(failure))
    assert checker.save(True).error
    assert checker.view().error


def test_semver_uses_numbers_not_lexicographic_order():
    assert _semver("v0.10.0") > _semver("0.2.0")
    assert _semver("0.2.0+build.1") == (0, 2, 0)
    assert _semver("0.2.0-rc1") is None
