import json
from copy import deepcopy
from dataclasses import replace

import pytest
from tests.contracts import test_llm_streaming as streams
from tests.contracts.test_llm_protocols import ANSWER, REQUEST, _make, _sent
from tests.contracts.test_llm_protocols import CASES as COMPLETE_CASES
from tests.helpers.http import Router

from litgleaner.adapters.llm.openai import OpenAIChatLLM
from litgleaner.ports.llm import StructuredStream

EFFORT_PATHS = {
    "anthropic": ("output_config", "effort"),
    "chat": ("reasoning_effort",),
    "responses": ("reasoning", "effort"),
    "gemini": ("generationConfig", "thinkingConfig", "thinkingLevel"),
}

EXTRA_PATHS = {
    "anthropic": ("output_config", "extra_option"),
    "chat": ("temperature",),
    "responses": ("reasoning", "summary"),
    "gemini": ("generationConfig", "thinkingConfig", "includeThoughts"),
}

CALLS = [
    *[(name, "complete") for name in COMPLETE_CASES],
    *[(name, "stream") for name in streams.CASES],
    ("chat", "complete_stream"),
    ("anthropic", "complete_stream"),
]


def _set(body, path, value):
    for key in path[:-1]:
        body = body.setdefault(key, {})
    body[path[-1]] = value


def _contains(body, path):
    for key in path[:-1]:
        body = body.get(key, {})
    return path[-1] in body


def _request_body(name, mode, extra_body, effort):
    if mode == "complete":
        cls, path, body = COMPLETE_CASES[name]
        router = Router().reply(path, json_body=body)
    else:
        cls, path, body = streams.CASES[name]
        router = Router().reply(path, body=body(), headers=streams.SSE)
    llm = _make(cls, router, extra_body=extra_body)
    try:
        if mode == "stream":
            text = streams.REQUEST
            list(llm.stream(text if effort is None else replace(text, reasoning_effort=effort)))
        else:
            request = REQUEST if effort is None else replace(REQUEST, reasoning_effort=effort)
            if mode == "complete":
                llm.complete(request)
            else:
                assert isinstance(llm, StructuredStream)
                assert list(llm.complete_stream(request))[-1].response.data == ANSWER
        return _sent(router)
    finally:
        llm.close()


@pytest.mark.parametrize(("name", "mode"), CALLS)
def test_reasoning_effort_overrides_extra_body_and_preserves_the_rest(name, mode, monkeypatch):
    if mode == "complete_stream":
        monkeypatch.setattr(streams, "PIECES", (json.dumps(ANSWER),))
    effort_path = EFFORT_PATHS[name]
    sibling_path = EXTRA_PATHS[name]
    baseline = _request_body(name, mode, {}, None)
    assert not _contains(baseline, effort_path)

    extra = {}
    _set(extra, sibling_path, True)
    _set(extra, effort_path, "low")
    expected = deepcopy(baseline)
    _set(expected, sibling_path, True)
    _set(expected, effort_path, "low")
    assert _request_body(name, mode, extra, None) == expected

    _set(expected, effort_path, "xhigh")
    assert _request_body(name, mode, extra, "xhigh") == expected


def test_catalog_uses_only_explicit_reasoning_levels_in_order():
    items = [
        {
            "id": "both-fields",
            "supported_reasoning_levels": [
                {"effort": "high"},
                "low",
                {"effort": "low"},
                {"effort": ["medium"]},
                {"level": "xhigh"},
                "HIGH",
                True,
            ],
            "reasoning_levels": ["medium", "high", {"effort": "low"}, "xhigh"],
        },
        {"id": "strings", "supported_reasoning_levels": ["medium", "low", "medium"]},
        {"id": "wrong-types", "reasoning_levels": "high", "supported_reasoning_levels": {}},
        {"id": "thinking-high", "capabilities": {"reasoning_levels": ["low"]}},
    ]
    router = Router().reply("/models", json_body={"data": items})
    llm = _make(OpenAIChatLLM, router)
    try:
        assert {model.id: model.reasoning_levels for model in llm.list_models()} == {
            "both-fields": ("high", "low", "medium", "xhigh"),
            "strings": ("medium", "low"),
            "wrong-types": (),
            "thinking-high": (),
        }
    finally:
        llm.close()
