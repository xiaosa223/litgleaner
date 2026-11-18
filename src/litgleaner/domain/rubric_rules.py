from typing import Literal

from pydantic import Field, model_validator

from litgleaner.domain.base import FrozenModel

PreprintPolicy = Literal["exempt", "baseline", "reject"]


class ExclusionRule(FrozenModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str
    condition: str
    requires_fulltext: bool = False

    @model_validator(mode="after")
    def _check_text(self) -> "ExclusionRule":
        if not self.label.strip() or not self.condition.strip():
            raise ValueError("排除项名称与触发条件不能为空")
        return self


class VenueImpactRule(FrozenModel):
    enabled: bool = False
    weight: int = Field(default=0, ge=0, le=50)
    preprint_policy: PreprintPolicy = "exempt"
    min_impact_factor: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    allowed_tiers: tuple[str, ...] = ()

    @property
    def uses_catalog(self) -> bool:
        return self.enabled or self.has_gates

    @property
    def has_gates(self) -> bool:
        return (
            self.min_impact_factor is not None
            or bool(self.allowed_tiers)
            or self.preprint_policy != "exempt"
        )


class CitationImpactRule(FrozenModel):
    enabled: bool = False
    weight: int = Field(default=0, ge=0, le=50)
    grace_days: int = Field(default=180, ge=0, le=3650)
    use_topic_citations: bool = True
    min_citations_after_years: tuple[int, int] | None = None

    @model_validator(mode="after")
    def _check_gate(self) -> "CitationImpactRule":
        if self.min_citations_after_years and min(self.min_citations_after_years) < 0:
            raise ValueError("被引门槛的年数和次数不能为负数")
        return self


class BibliometricsConfig(FrozenModel):
    venue_impact: VenueImpactRule = VenueImpactRule()
    citation_impact: CitationImpactRule = CitationImpactRule()

    @property
    def affects_policy(self) -> bool:
        return (
            self.venue_impact.uses_catalog
            or self.citation_impact.enabled
            or self.citation_impact.min_citations_after_years is not None
        )
