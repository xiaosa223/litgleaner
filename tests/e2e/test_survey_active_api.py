"""首页“课题调研”读取进行中的调研（ADR 0015 决定 7）：只读任务表，不联网、不调用模型。"""

from tests.e2e.test_survey_server_cli import (  # noqa: F401  survey_ui 是 pytest fixture
    _confirm,
    _preview,
    survey_ui,
)

ACTIVE = "/api/surveys/active"


def test_no_survey_means_empty_list(survey_ui):  # noqa: F811
    _, source, client, _ = survey_ui
    assert client.get(ACTIVE).json() == []
    assert source.calls == []


def test_confirmed_survey_is_listed_until_its_job_finishes(survey_ui):  # noqa: F811
    harness, source, client, csrf = survey_ui
    plan = _preview(client, csrf)
    queued = _confirm(client, csrf, plan["id"]).json()
    calls = len(source.calls)
    assert client.get(ACTIVE).json() == [{"topic_id": plan["topic_id"], "run_id": queued["run_id"]}]
    harness.ctx.store.jobs.mark_done(f"survey:{queued['run_id']}", harness.ctx.now_iso())
    assert client.get(ACTIVE).json() == []
    assert len(source.calls) == calls and harness.llm_calls() == 0


def test_previews_alone_are_not_active(survey_ui):  # noqa: F811
    _, _, client, csrf = survey_ui
    _preview(client, csrf)
    assert client.get(ACTIVE).json() == []


def test_requires_a_session(survey_ui):  # noqa: F811
    _, _, client, _ = survey_ui
    client.cookies.clear()
    assert client.get(ACTIVE).status_code == 401
