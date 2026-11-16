from collections.abc import Iterator

from litgleaner.adapters.llm.base import (
    HttpLLM,
    parse_json_object,
    relax_schema,
    schema_instruction,
)
from litgleaner.domain.errors import LitGleanerError, ModelUsage
from litgleaner.ports.llm import (
    LLMRequest,
    LLMResponse,
    StreamDone,
    StructuredDone,
    StructuredEvent,
    TextDelta,
)


def complete_stream(llm: HttpLLM, request: LLMRequest) -> Iterator[StructuredEvent]:
    native = llm._options.structured == "native"
    system = request.system if native else request.system + schema_instruction(request.schema)
    body = llm._stream_body(request)
    body.update(llm._body(request, system, relax_schema(request.schema) if native else None))
    text: list[str] = []
    events = llm._stream(request, body)
    try:
        for event in events:
            if isinstance(event, StreamDone):
                yield _finish(llm, text, event)
                return
            if isinstance(event, TextDelta):
                text.append(event.text)
            yield event
    except LitGleanerError as error:
        yield StructuredDone(error=error)
    finally:
        events.close()


def _finish(llm: HttpLLM, text: list[str], done: StreamDone) -> StructuredDone:
    usage = ModelUsage(done.model, done.input_tokens, done.output_tokens, done.cost_usd)
    error = done.error
    if error is None:
        try:
            data = parse_json_object("".join(text), llm.service)
            return StructuredDone(
                LLMResponse(data, done.model, done.input_tokens, done.output_tokens, done.cost_usd)
            )
        except LitGleanerError as failure:
            error = failure
    if isinstance(error, LitGleanerError):
        error.model_usage = usage
    return StructuredDone(error=error)
