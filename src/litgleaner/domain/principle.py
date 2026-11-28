from typing import Literal

from pydantic import Field

from litgleaner.domain.base import FrozenModel


class PrincipleSettings(FrozenModel):
    enabled: bool = Field(default=False, strict=True)


class PrincipleValue(FrozenModel):
    label: str
    value: str


class PrincipleStep(FrozenModel):
    step_index: int = Field(ge=1, le=6)
    title: str
    caption: str
    formula: str | None = None
    values: tuple[PrincipleValue, ...] = ()
    quote: str
    verified: bool = False
    page: int | None = Field(default=None, ge=0)
    image_prompt: str = ""


class PrincipleStoryboard(FrozenModel):
    title: str
    summary: str
    steps: tuple[PrincipleStep, ...] = Field(min_length=3, max_length=6)


class PrincipleResult(PrincipleStoryboard):
    id: str
    mode: Literal["code", "image_gif"]
    gif_url: str | None = None
