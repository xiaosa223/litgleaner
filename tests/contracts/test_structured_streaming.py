import json
from pathlib import Path

import pytest
from tests.helpers.http import Router

from litgleaner.adapters.fakes.llm import FakeLLM
from litgleaner.adapters.llm.anthropic import AnthropicMessagesLLM
from litgleaner.adapters.llm.openai import OpenAIChatLLM, OpenAIResponsesLLM
from litgleaner.domain.errors import TransientError
from litgleaner.ports.llm import LLMRequest, StructuredDone, StructuredStream, TextDelta

FIXTURES = Path(__file__).parents[1] / "fixtures" / "structured_streaming"
SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}}
REQUEST = LLMRequest("ask", "m1", "system", "question", SCHEMA)


@pytest.mark.parametrize(
    ("adapter", "path", "fixture", "schema_key"),
    [
        (OpenAIChatLLM, "/chat/completions", "chat.sse", "response_format"),
        (AnthropicMessagesLLM, "/v1/messages", "anthropic.sse", "output_config"),
    ],
)
def test_structured_http_deltas_schema_usage(adapter, path, fixture, schema_key):
    router = Router().reply(path, body=(FIXTURES / fixture).read_bytes())
    llm = adapter("main", {"prices": {"m1": [1, 2]}}, None, transport=router.transport)
    assert isinstance(llm, StructuredStream)
    events = list(llm.complete_stream(REQUEST))
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == '{"answer":"论文"}'
    assert isinstance(events[-1], StructuredDone)
    response = events[-1].response
    assert response is not None and response.data == {"answer": "论文"}
    assert (response.input_tokens, response.output_tokens) == (100, 20)
    assert response.cost_usd == pytest.approx(0.00014)
    sent = json.loads(router.requests[0].content)
    assert sent["stream"] is True and schema_key in sent


def test_optional_protocol_is_not_added_to_other_http_adapters():
    assert not isinstance(OpenAIResponsesLLM("other", {}, None), StructuredStream)


def test_prompt_structure_and_failure_preserve_known_usage():
    body = (FIXTURES / "chat.sse").read_bytes().replace(b'\\"answer\\"', b'\\"bad')
    router = Router().reply("/chat/completions", body=body)
    llm = OpenAIChatLLM("main", {"structured": "prompt"}, None, transport=router.transport)
    events = list(llm.complete_stream(REQUEST))
    assert isinstance(events[-1], StructuredDone)
    error = events[-1].error
    assert isinstance(error, TransientError)
    assert error.model_usage is not None and error.model_usage.input_tokens == 100
    sent = json.loads(router.requests[0].content)
    assert "response_format" not in sent
    assert "JSON Schema" in sent["messages"][0]["content"]


def test_fake_structured_stream_calls_complete_once():
    fake = FakeLLM()
    fake.overrides["ask"] = {"answer": "论文"}
    events = list(fake.complete_stream(REQUEST))
    assert len(fake.calls) == 1
    assert json.loads("".join(e.text for e in events if isinstance(e, TextDelta))) == {
        "answer": "论文"
    }
    assert isinstance(events[-1], StructuredDone) and events[-1].response is not None
