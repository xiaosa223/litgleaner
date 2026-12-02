"""所有 LLM 调用的唯一入口：预算、提示词、不可信隔离、输出校验、费用记录。"""

import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import ceil
from typing import Any

from jsonschema import Draft202012Validator, ValidationError

from litgleaner.application.llm_completion import (
    LLMOutputInvalid,
    LLMResult,
    StructuredCompletion,
)
from litgleaner.domain.errors import (
    BudgetExceeded,
    LitGleanerError,
    ModelConfigurationRequired,
    TaskBudgetExceeded,
)
from litgleaner.domain.evidence import wrap_untrusted
from litgleaner.domain.hashing import stable_hash
from litgleaner.ports.llm import (
    LLM,
    LLMCall,
    LLMImage,
    LLMRequest,
    LLMResponse,
    StreamDone,
    TextDelta,
    TextRequest,
    Thinking,
)
from litgleaner.ports.store import RunRepo

__all__ = [
    "LLMGateway",
    "LLMOutputInvalid",
    "LLMResult",
    "Prompt",
    "TaskRoute",
    "TextResult",
    "TextStream",
]


@dataclass(frozen=True)
class Prompt:
    name: str
    text: str

    @property
    def version(self) -> str:
        return stable_hash(self.text)

    def render(self, variables: Mapping[str, str]) -> str:
        rendered = self.text
        for name, value in variables.items():
            rendered = rendered.replace("{{" + name + "}}", value)
        return rendered


@dataclass(frozen=True)
class TaskRoute:
    llm: LLM
    model: str
    prompt: Prompt
    provider_version: str = ""
    daily_budget_usd: float | None = None
    reasoning_effort: str | None = None


@dataclass(frozen=True)
class TextResult:
    text: str
    model: str
    prompt_version: str


class TextStream:
    """流式文本：迭代得到文本增量，推理模型思考时先得到一次 Thinking；迭代完成后 result 才有值。

    费用在流结束时（包括出错时）记录。
    """

    def __init__(
        self, gateway: "LLMGateway", task: str, request: TextRequest, paper_id: str | None
    ) -> None:
        self._gateway = gateway
        self._task = task
        self._request = request
        self._paper_id = paper_id
        self.result: TextResult | None = None

    def __iter__(self) -> Iterator[str | Thinking]:
        route = self._gateway.require_route(self._task)
        self._gateway.check_budget(self._task)
        parts: list[str] = []
        for event in route.llm.stream(self._request):
            if isinstance(event, Thinking):
                yield event
            elif isinstance(event, TextDelta):
                parts.append(event.text)
                yield event.text
            elif isinstance(event, StreamDone):
                self._gateway.record_stream(self._task, event, self._paper_id)
                if event.error is None:
                    self.result = TextResult("".join(parts), event.model, route.prompt.version)


@dataclass(frozen=True)
class LLMGateway:
    routes: Mapping[str, TaskRoute]
    runs: RunRepo
    daily_budget_usd: float
    clock: Callable[[], datetime]
    scope_id: str | None = None
    # 价格未知的模型每日 token 上限（输入加输出，ADR 0013）；0 表示禁止调用
    daily_tokens_unpriced: int = 2_000_000

    def require_route(self, task: str) -> TaskRoute:
        route = self.routes.get(task)
        if route is None:
            raise ModelConfigurationRequired(task)
        return route

    def prompt_version(self, task: str) -> str:
        return self.require_route(task).prompt.version

    def call(
        self,
        task: str,
        variables: Mapping[str, str],
        untrusted: str,
        schema: Mapping[str, Any],
        *,
        paper_id: str | None = None,
    ) -> LLMResult:
        stream = self._completion(task, variables, untrusted, schema, paper_id, streaming=False)
        for _event in stream:
            pass
        if stream.result is None:
            raise LLMOutputInvalid("模型未返回完成结果")
        return stream.result

    def complete_stream(
        self,
        task: str,
        variables: Mapping[str, str],
        untrusted: str,
        schema: Mapping[str, Any],
        *,
        paper_id: str | None = None,
        images: tuple[LLMImage, ...] = (),
    ) -> StructuredCompletion:
        return self._completion(
            task, variables, untrusted, schema, paper_id, streaming=True, images=images
        )

    def _completion(
        self,
        task: str,
        variables: Mapping[str, str],
        untrusted: str,
        schema: Mapping[str, Any],
        paper_id: str | None,
        *,
        streaming: bool,
        images: tuple[LLMImage, ...] = (),
    ) -> StructuredCompletion:
        route = self.require_route(task)
        if streaming:
            self.check_budget(task)
        request = LLMRequest(
            task,
            route.model,
            route.prompt.render(variables),
            wrap_untrusted(untrusted),
            schema,
            images=images,
            reasoning_effort=route.reasoning_effort,
        )
        return StructuredCompletion(self, request, paper_id, streaming=streaming)

    def validate_completion(
        self, request: LLMRequest, response: LLMResponse, paper_id: str | None
    ) -> str | None:
        errors = sorted(Draft202012Validator(request.schema).iter_errors(response.data), key=str)
        self._record(
            request.task,
            self.require_route(request.task),
            response,
            ok=not errors,
            paper_id=paper_id,
        )
        return _problem(errors[0]) if errors else None

    def record_completion_error(
        self, task: str, error: LitGleanerError, paper_id: str | None
    ) -> None:
        if (usage := error.model_usage) is not None:
            response = LLMResponse(
                {}, usage.model, usage.input_tokens, usage.output_tokens, usage.cost_usd
            )
            self._record(task, self.require_route(task), response, ok=False, paper_id=paper_id)

    def stream(
        self,
        task: str,
        variables: Mapping[str, str],
        untrusted: str,
        *,
        paper_id: str | None = None,
    ) -> TextStream:
        """纯文本流式调用（ADR 0004）。预算在开始前检查；内容由调用方在结束后校验。"""
        route = self.require_route(task)
        self.check_budget(task)
        request = TextRequest(
            task=task,
            model=route.model,
            system=route.prompt.render(variables),
            user=wrap_untrusted(untrusted),
            reasoning_effort=route.reasoning_effort,
        )
        return TextStream(self, task, request, paper_id)

    def record_stream(self, task: str, done: StreamDone, paper_id: str | None) -> None:
        self._record(
            task,
            self.require_route(task),
            LLMResponse({}, done.model, done.input_tokens, done.output_tokens, done.cost_usd),
            ok=done.error is None,
            paper_id=paper_id,
        )

    def check_budget(self, task: str | None = None, *, additional_cost: float = 0.0) -> None:
        """先查全局、再查任务 UTC 日预算；连接测试不占业务任务限额。"""
        route = self.require_route(task) if task is not None else None
        now = self.clock().astimezone(UTC)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        spent = self.runs.llm_cost_since(day_start.isoformat())
        if spent >= self.daily_budget_usd or spent + additional_cost > self.daily_budget_usd:
            raise BudgetExceeded(f"今日 LLM 费用及本次预计费用超过可用预算 {self.daily_budget_usd}")
        if route is not None and route.llm.price(route.model) is None:
            used = self.runs.llm_unpriced_tokens_since(day_start.isoformat())
            if used >= self.daily_tokens_unpriced:
                raise BudgetExceeded(
                    f"今日价格未知模型已用 {used} token，达到上限 {self.daily_tokens_unpriced}"
                )
        if task is not None and route is not None and route.daily_budget_usd is not None:
            spent = self.runs.llm_cost_since(day_start.isoformat(), task=task)
            if spent >= route.daily_budget_usd or spent + additional_cost > route.daily_budget_usd:
                retry = ceil((day_start + timedelta(days=1) - now).total_seconds())
                raise TaskBudgetExceeded(task, spent, route.daily_budget_usd, retry)

    def _record(
        self,
        task: str,
        route: TaskRoute,
        response: LLMResponse,
        ok: bool,
        *,
        paper_id: str | None = None,
    ) -> None:
        self.runs.record_llm_call(
            LLMCall(
                task=task,
                model=response.model,
                prompt_version=route.prompt.version,
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                cost_usd=response.cost_usd,
                ok=ok,
                paper_id=paper_id,
                scope_id=self.scope_id,
            ),
            self.clock().astimezone(UTC).isoformat(),
        )


def _problem(error: ValidationError) -> str:
    """路径里的键名来自不可信的模型输出，进修复提示词前只保留安全字符。"""
    path = re.sub(r"[^A-Za-z0-9_$.\[\]]", "", error.json_path)[:80]
    rule = re.sub(r"[^A-Za-z0-9_]", "", str(error.validator))[:40]
    value = error.validator_value
    limit = f"={value}" if isinstance(value, int | float) and not isinstance(value, bool) else ""
    return f"{path} 违反 {rule}{limit}"
