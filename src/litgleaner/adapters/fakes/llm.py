"""假大模型：输出完全确定。论文内容里的标记决定结果，方便测试和演示。"""

import json
import re
from collections.abc import Iterator, Mapping
from typing import Any

from litgleaner.adapters.fakes.llm_learning import fake_evaluate, fake_guide
from litgleaner.ports.llm import (
    LLMRequest,
    LLMResponse,
    StreamDone,
    StreamEvent,
    StructuredDone,
    StructuredEvent,
    TextDelta,
    TextRequest,
)

_LEVEL = re.compile(r"\[\[level:(\d)\]\]")
_DEFAULT_LEVEL = 3
_COST_PER_CALL = 0.001
_UNTRUSTED = re.compile(r"</?untrusted_paper>")
_MARKER = re.compile(r"^\s*(\[\[\d+\]\])\s*(.*)$")


_DRAFT: Mapping[str, Any] = {
    "include": [
        {
            "term": "demo term",
            "reason": "演示理由：对应研究内容",
            "synonyms": ["demo synonym"],
            "anchor": False,
        }
    ],
    "anchor_works": [],
    "exclude": [],
    "glossary": [{"term": "demo term", "translation": "演示术语", "definition": "演示释义"}],
}
_PROFILE: Mapping[str, Any] = {
    "name": "演示课题",
    "background": "演示背景",
    "content": "演示内容",
    "goals": ["演示目标一", "演示目标二"],
}
_FIXED: Mapping[str, Mapping[str, Any]] = {
    "relate": {"relations": []},
    "draft": _DRAFT,
    "profile": _PROFILE,
}


_BY_TASK = {"guide": fake_guide, "evaluate": fake_evaluate}


class FakeLLM:
    def __init__(self) -> None:
        self.calls: list[LLMRequest] = []
        self.fail_next: list[Exception] = []
        self.fail_tasks: dict[str, list[Exception]] = {}
        self.overrides: dict[str, Mapping[str, Any]] = {}
        self.text_calls: list[TextRequest] = []
        self.text_overrides: dict[str, str] = {}

    def price(self, model: str) -> tuple[float, float] | None:
        """固定价格，便于测试费用估算。"""
        return (1.0, 2.0)

    def close(self) -> None:
        """假适配器没有需要关闭的资源。"""

    def stream(self, request: TextRequest) -> Iterator[StreamEvent]:
        """纯文本流：默认把每个编号行译成“[[n]] 【译】原文”，分两段吐出，便于测试增量显示。"""
        self.text_calls.append(request)
        if self.fail_next:
            raise self.fail_next.pop(0)
        text = self.text_overrides.get(request.task)
        if text is None:
            inner = _UNTRUSTED.sub("", request.user)
            matches = (_MARKER.match(line) for line in inner.splitlines())
            text = "\n".join(f"{m.group(1)} 【译】{m.group(2)}" for m in matches if m)
        middle = len(text) // 2
        for piece in (text[:middle], text[middle:]):
            if piece:
                yield TextDelta(piece)
        yield StreamDone(request.model, 100, 20, _COST_PER_CALL)

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        if self.fail_next:
            raise self.fail_next.pop(0)
        if self.fail_tasks.get(request.task):
            raise self.fail_tasks[request.task].pop(0)
        data = self.overrides.get(request.task) or self._answer(request)
        return LLMResponse(data, request.model, 100, 20, _COST_PER_CALL)

    def complete_stream(self, request: LLMRequest) -> Iterator[StructuredEvent]:
        try:
            response = self.complete(request)
        except Exception as error:
            yield StructuredDone(error=error)
            return
        text = json.dumps(dict(response.data), ensure_ascii=False)
        middle = len(text) // 2
        yield TextDelta(text[:middle])
        yield TextDelta(text[middle:])
        yield StructuredDone(response)

    def _answer(self, request: LLMRequest) -> Mapping[str, Any]:
        if fixed := _FIXED.get(request.task):
            return fixed
        if handler := _BY_TASK.get(request.task):
            return handler(request.user)
        if request.task in {"outline", "map"}:
            return self._outline(request) if request.task == "outline" else self._topic_map(request)
        if request.task == "triage":
            relevant = "[[irrelevant]]" not in request.user
            return {"relevant": relevant, "reason": "演示判断"}
        if request.task == "extract":
            return self._extraction()
        return self._assessment(request)

    def _extraction(self) -> Mapping[str, Any]:
        return {
            "summary": "演示总结",
            "conclusion": "演示结论",
            "innovation": "演示创新点",
            "key_concepts": [],
            "limitations": [
                {"text": "演示不足", "source": "author", "quote": "We found it works.", "page": 1}
            ],
            "problem": None,
            "prior_gap": None,
            "approach": None,
            "method": None,
            "claims": [],
            "datasets": [],
            "metrics": [],
            "results": [],
            "code_data": [],
            "questions": [
                {"question": question, "answer": None}
                for question in ("本文研究什么问题？", "本文采用什么方法？", "结论有哪些适用条件？")
            ],
            "highlights": [],
        }

    def _topic_map(self, request: LLMRequest) -> Mapping[str, Any]:
        records = json.loads(_UNTRUSTED.sub("", request.user))["papers"]
        ids = [record["paper_id"] for record in records]
        return {
            "groups": [
                {
                    "name": f"演示方向 {index + 1}",
                    "description": "按输入论文生成的演示分组。",
                    "paper_ids": ids[index::5],
                }
                for index in range(5)
            ]
        }

    def _outline(self, request: LLMRequest) -> Mapping[str, Any]:
        records = json.loads(_UNTRUSTED.sub("", request.user))["papers"]
        ids = [record["paper_id"] for record in records]
        count = min(3, len(ids))
        return {
            "groups": [
                {
                    "name": f"演示提纲 {index + 1}",
                    "description": "对已发送论文的演示分组，属于模型概括。",
                    "goal_ids": [],
                    "paper_ids": ids[index::count],
                }
                for index in range(count)
            ],
            "gaps": [],
        }

    def _assessment(self, request: LLMRequest) -> Mapping[str, Any]:
        match = _LEVEL.search(request.user)
        level = int(match.group(1)) if match else _DEFAULT_LEVEL
        keys = request.schema["properties"]["dimensions"]["required"]
        answer = {"level": level, "reason": "演示理由", "quote": None}
        data: dict[str, Any] = {"dimensions": dict.fromkeys(keys, answer), "goal_links": []}
        if schema := request.schema["properties"].get("exclusions"):
            data["exclusions"] = {
                key: {"triggered": False, "reason": "演示判断", "quote": None}
                for key in schema["required"]
            }
        return data
