from collections.abc import Callable, Mapping

from litgleaner.adapters.fakes.llm import FakeLLM
from litgleaner.adapters.llm.acp import AcpLLM
from litgleaner.adapters.llm.anthropic import AnthropicMessagesLLM
from litgleaner.adapters.llm.gemini import GeminiLLM
from litgleaner.adapters.llm.openai import OpenAIChatLLM, OpenAIResponsesLLM
from litgleaner.bootstrap_args import BuildArgs, _llm_key, chatgpt_plan
from litgleaner.infra.config import CHATGPT_PLAN_PROTOCOL
from litgleaner.ports.llm import LLM

LLMS: Mapping[str, Callable[[BuildArgs], LLM]] = {
    "fake_llm": lambda _: FakeLLM(),
    "anthropic_messages": lambda a: AnthropicMessagesLLM(a.name, a.options, _llm_key(a)),
    "openai_chat": lambda a: OpenAIChatLLM(a.name, a.options, _llm_key(a)),
    "openai_responses": lambda a: OpenAIResponsesLLM(a.name, a.options, _llm_key(a)),
    CHATGPT_PLAN_PROTOCOL: chatgpt_plan,
    "gemini": lambda a: GeminiLLM(a.name, a.options, _llm_key(a)),
    "acp": lambda a: AcpLLM(a.name, a.options, data_dir=a.data_dir or a.root / "data"),
}
