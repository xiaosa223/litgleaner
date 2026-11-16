from collections.abc import Generator, Iterator, Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from litgleaner.domain.errors import BudgetExceeded, LitGleanerError, TransientError
from litgleaner.ports.llm import (
    LLM,
    LLMRequest,
    LLMResponse,
    StructuredDone,
    StructuredEvent,
    StructuredStream,
)

if TYPE_CHECKING:
    from litgleaner.application.llm_gateway import LLMGateway


@dataclass(frozen=True)
class LLMResult:
    data: Mapping[str, Any]
    model: str
    prompt_version: str


class LLMOutputInvalid(TransientError):
    pass


def _events(
    llm: LLM, request: LLMRequest, streaming: bool
) -> Generator[StructuredEvent, None, None]:
    if streaming and isinstance(llm, StructuredStream):
        yield from llm.complete_stream(request)
    else:
        yield StructuredDone(llm.complete(request))


class StructuredCompletion:
    def __init__(
        self,
        gateway: "LLMGateway",
        request: LLMRequest,
        paper_id: str | None,
        *,
        streaming: bool,
    ) -> None:
        self._gateway = gateway
        self._request = request
        self._paper_id = paper_id
        self._streaming = streaming
        self.result: LLMResult | None = None
        self._response: LLMResponse | None = None
        self._consumed = False
        self.attempt = 0

    def __iter__(self) -> Iterator[StructuredEvent]:
        if self._consumed:
            raise RuntimeError("模型输出只能消费一次")
        self._consumed = True
        request = self._request
        for attempt in range(2):
            self.attempt = attempt + 1
            yield from self._attempt(request)
            if self._response is None:
                raise LLMOutputInvalid("模型流未返回完成事件")
            problem = self._gateway.validate_completion(request, self._response, self._paper_id)
            if problem is None:
                route = self._gateway.require_route(request.task)
                self.result = LLMResult(
                    self._response.data, self._response.model, route.prompt.version
                )
                yield StructuredDone(self._response)
                return
            if attempt == 0:
                try:
                    self._gateway.check_budget(request.task)
                except BudgetExceeded:
                    raise LLMOutputInvalid(f"{request.task} 输出不符合结构：{problem}") from None
                repair = (
                    f"{request.system}\n\n上一次输出不符合要求的 JSON 结构（{problem}），"
                    "请严格按结构重新输出。"
                )
                request = replace(request, system=repair)
        raise LLMOutputInvalid(f"{request.task} 输出不符合结构：{problem}")

    def _attempt(self, request: LLMRequest) -> Iterator[StructuredEvent]:
        route = self._gateway.require_route(request.task)
        self._gateway.check_budget(request.task)
        events = _events(route.llm, request, self._streaming)
        self._response = None
        try:
            for event in events:
                if isinstance(event, StructuredDone):
                    if event.error is not None:
                        raise event.error
                    self._response = event.response
                    return
                yield event
        except LitGleanerError as error:
            self._gateway.record_completion_error(request.task, error, self._paper_id)
            raise
        finally:
            events.close()
