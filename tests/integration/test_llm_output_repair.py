"""输出不符合结构时带上校验原因让模型修一次（ADR 0015 减少调研失败）。"""

from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from litgleaner.application.llm_gateway import LLMGateway, LLMOutputInvalid, Prompt, TaskRoute
from litgleaner.infra.db.migrate import upgrade_database
from litgleaner.infra.db.store import SqlStore
from litgleaner.ports.llm import LLM, LLMResponse

SCHEMA = {
    "type": "object",
    "required": ["quote"],
    "properties": {"quote": {"type": "string", "maxLength": 10}},
}
LONG = {"quote": "Our contributions are threefold and very long"}


@pytest.fixture
def gateway(tmp_path):
    url = f"sqlite:///{tmp_path / 'repair.db'}"
    upgrade_database(url)
    store = SqlStore(url)
    llm = Mock(spec=LLM)
    route = TaskRoute(llm, "m", Prompt("assess", "评估这篇论文"), daily_budget_usd=None)
    subject = LLMGateway(
        {"assess": route}, store.runs, 10, lambda: datetime(2026, 11, 15, tzinfo=UTC)
    )
    yield subject, llm, store
    store.dispose()


def test_invalid_output_is_repaired_once_with_the_reason(gateway):
    subject, llm, store = gateway
    llm.complete.side_effect = [
        LLMResponse(LONG, "m", 10, 5, 0.01),
        LLMResponse({"quote": "short"}, "m", 10, 5, 0.01),
    ]
    result = subject.call("assess", {}, "paper", SCHEMA)
    assert result.data == {"quote": "short"}
    second = llm.complete.call_args_list[1].args[0]
    assert "quote" in second.system and "maxLength" in second.system
    assert store.runs.llm_call_count() == 2


def test_second_invalid_output_fails_with_the_field_path_not_the_value(gateway):
    subject, llm, _store = gateway
    llm.complete.return_value = LLMResponse(LONG, "m", 10, 5, 0.01)
    with pytest.raises(LLMOutputInvalid) as caught:
        subject.call("assess", {}, "paper", SCHEMA)
    assert llm.complete.call_count == 2
    message = str(caught.value)
    assert "$.quote" in message and "maxLength" in message
    assert "threefold" not in message
