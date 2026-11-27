"""首次模型操作的配置与真实能力探测；只发送固定的短测试内容。"""

from contextlib import closing, suppress
from dataclasses import dataclass, replace

from jsonschema import Draft202012Validator

from litgleaner.application.context import AppContext
from litgleaner.application.llm_gateway import Prompt, TaskRoute
from litgleaner.domain.errors import BudgetExceeded, InvalidRequest, LitGleanerError, ModelUsage
from litgleaner.ports.llm import (
    LLM,
    LLMCall,
    LLMRequest,
    LLMResponse,
    ModelCatalog,
    ModelInfo,
    StreamDone,
    TextDelta,
    TextRequest,
)
from litgleaner.ports.local_agents import AgentProbe
from litgleaner.ports.model_settings import (
    CatalogDraft,
    ModelDraft,
    ModelSettings,
    ModelSettingsView,
    probe_output_tokens,
)

_SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean", "const": True}},
    "required": ["ok"],
    "additionalProperties": False,
}
_TASK = "configuration_test"


@dataclass(frozen=True)
class ProbeResult:
    ok: bool
    capabilities: tuple[str, ...]
    cost_usd: float | None  # None：有调用价格未知（ADR 0013）
    estimated_usd: float | None  # None：草稿没有价格
    code: str | None = None


def status(settings: ModelSettings) -> ModelSettingsView:
    return settings.view()


def save(settings: ModelSettings, draft: ModelDraft) -> ModelSettingsView:
    return settings.save(draft)


def _record(
    ctx: AppContext,
    model: str,
    tokens: tuple[int, int],
    cost: float | None,
    ok: bool,
    *,
    costs: list[float | None],
) -> None:
    costs.append(cost)
    ctx.store.runs.record_llm_call(
        LLMCall(_TASK, model, "connection-probe-1", *tokens, cost, ok), ctx.now_iso()
    )


def _structured(ctx: AppContext, llm: LLM, draft: ModelDraft, costs: list[float | None]) -> None:
    ctx.llm.check_budget(_TASK)
    result = llm.complete(
        LLMRequest(_TASK, draft.model, 'Return {"ok":true}.', "Connection test.", _SCHEMA)
    )
    valid = Draft202012Validator(_SCHEMA).is_valid(result.data)
    _record(
        ctx,
        result.model,
        (result.input_tokens, result.output_tokens),
        result.cost_usd,
        valid,
        costs=costs,
    )
    if not valid:
        raise ValueError("probe_schema_invalid")


def _stream(ctx: AppContext, llm: LLM, draft: ModelDraft, costs: list[float | None]) -> None:
    ctx.llm.check_budget(_TASK)
    content = False
    done = False
    for event in llm.stream(TextRequest(_TASK, draft.model, "Reply with OK.", "Connection test.")):
        if isinstance(event, TextDelta):
            content |= bool(event.text.strip())
        elif isinstance(event, StreamDone):
            done = event.error is None
            _record(
                ctx,
                event.model,
                (event.input_tokens, event.output_tokens),
                event.cost_usd,
                done,
                costs=costs,
            )
    if not content or not done:
        raise ValueError("probe_stream_invalid")


def _estimate(draft: ModelDraft) -> float | None:
    """上限估计：最多两次调用，每次输出不超过测试上限；价格未知时无法估计。"""
    if draft.input_price is None or draft.output_price is None:
        return None
    tokens = probe_output_tokens(draft)
    return 2 * (128 * draft.input_price + tokens * draft.output_price) / 1_000_000


def _total(costs: list[float | None]) -> float | None:
    known = [cost for cost in costs if cost is not None]
    return None if len(known) < len(costs) else sum(known)


def list_models(settings: ModelSettings, source: CatalogDraft) -> tuple[ModelInfo, ...]:
    """按草稿的协议、地址、密钥列出可用模型（ADR 0013）。不计费、不写配置。"""
    client = settings.catalog_client(source)
    try:
        if not isinstance(client, ModelCatalog):
            raise InvalidRequest("model_list_unsupported")
        return client.list_models()
    finally:
        with suppress(Exception):
            client.close()


def probe(ctx: AppContext, settings: ModelSettings, draft: ModelDraft) -> ProbeResult:
    capabilities: list[str] = []
    costs: list[float | None] = []
    estimated = _estimate(draft)
    llm: LLM | None = None
    try:
        llm = settings.client(draft)
        route = TaskRoute(llm, draft.model, Prompt(_TASK, "connection test"))
        ctx = replace(ctx, llm=replace(ctx.llm, routes={_TASK: route}))
        if llm.price(draft.model) is None:
            estimated = None
        if set(draft.tasks) - {"translate"}:
            _structured(ctx, llm, draft, costs)
            capabilities.append("structured")
        if "translate" in draft.tasks:
            _stream(ctx, llm, draft, costs)
            capabilities.append("stream")
        return ProbeResult(True, tuple(capabilities), _total(costs), estimated)
    except (BudgetExceeded, InvalidRequest):
        raise
    except Exception as error:
        if isinstance(error, LitGleanerError) and (usage := error.model_usage) is not None:
            _record(
                ctx,
                usage.model,
                (usage.input_tokens, usage.output_tokens),
                usage.cost_usd,
                False,
                costs=costs,
            )
        # 提供方错误可能回显认证头或请求体；界面只收到固定错误码。
        return ProbeResult(
            False, tuple(capabilities), _total(costs), estimated, "model_connection_failed"
        )
    finally:
        if llm is not None:
            with suppress(Exception):
                llm.close()


def probe_agent(ctx: AppContext, client: LLM) -> AgentProbe:
    with closing(client):
        try:
            gateway = replace(
                ctx.llm,
                routes={"ask": TaskRoute(client, "default", Prompt("ask", "connection test"))},
            )
            gateway.check_budget("ask")
            response = client.complete(
                LLMRequest(
                    "ask",
                    "default",
                    "Return only the JSON object requested. Do not use tools.",
                    'Connection test. Return {"ok":true}.',
                    _SCHEMA,
                )
            )
            valid = Draft202012Validator(_SCHEMA).is_valid(response.data)
            _record_agent_probe(ctx, response, valid)
            return AgentProbe(True) if valid else AgentProbe(False, "agent_test_failed")
        except BudgetExceeded:
            return AgentProbe(False, "budget_exceeded")
        except Exception as error:
            if isinstance(error, LitGleanerError) and error.model_usage is not None:
                _record_agent_probe(ctx, error.model_usage, False)
            return AgentProbe(False, "agent_test_failed")


def _record_agent_probe(ctx: AppContext, usage: LLMResponse | ModelUsage, valid: bool) -> None:
    ctx.store.runs.record_llm_call(
        LLMCall(
            "configuration_test",
            usage.model,
            "local-agent-probe-1",
            usage.input_tokens,
            usage.output_tokens,
            usage.cost_usd,
            valid,
        ),
        ctx.now_iso(),
    )
