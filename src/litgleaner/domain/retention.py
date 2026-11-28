from typing import Annotated, Literal

from pydantic import Field, field_validator

from litgleaner.domain.base import FrozenModel

Days = Annotated[int, Field(strict=True, ge=0, le=36500)]


class RetentionPolicy(FrozenModel):
    principle_gif_days: Days | None = 30
    raw_days: Days | None = 30
    parser_raw_days: Days | None = 30
    pdf_days: Days | None = 180
    doc_days: Days | None = 90
    keep_must_read: Literal[True] = True
    keep_library_entries: Literal[True] = True

    @field_validator("keep_must_read", "keep_library_entries", mode="before")
    @classmethod
    def _required_protection(cls, value: object) -> object:
        if value is not True:
            raise ValueError("安全保护必须为 true，不能关闭必读论文或文献库条目的保留")
        return value
