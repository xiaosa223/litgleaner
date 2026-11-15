from typer.testing import CliRunner

from litgleaner.cli import app


def test_draft_cli_preview_lists_anchors_without_model_calls(harness, monkeypatch):
    monkeypatch.setattr("litgleaner.cli_shared.context_or_exit", lambda _: harness.ctx)
    result = CliRunner().invoke(app, ["topic", "draft", "alpha-topic"])
    assert result.exit_code == 0, result.output
    assert "锚点词" in result.output and "锚点论文" in result.output
    assert harness.llm_calls() == 0
