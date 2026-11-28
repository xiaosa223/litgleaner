from pydantic import Field

from litgleaner.domain.base import FrozenModel
from litgleaner.infra.config_llm import AdapterConfig


class ImageSettings(FrozenModel):
    generator: AdapterConfig | None = Field(default=None)
