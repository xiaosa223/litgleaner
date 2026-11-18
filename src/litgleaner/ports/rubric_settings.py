from typing import Protocol

from litgleaner.domain.base import FrozenModel
from litgleaner.domain.rubric import (
    BibliometricsConfig,
    Dimension,
    ExclusionRule,
    Gate,
    Provisional,
    Rubric,
    Tier,
)
from litgleaner.domain.rubric_presets import RubricPreset
from litgleaner.domain.venues import VenueEntry, VenueImportMode


class RubricCatalogView(FrozenModel):
    dimension_pool: tuple[Dimension, ...]
    presets: tuple[RubricPreset, ...]
    venue_count: int


class ReassessPreview(FrozenModel):
    papers: int
    estimated_usd: float | None


class TopicRubricView(FrozenModel):
    topic_id: str
    rubric: Rubric
    shared_with: tuple[str, ...]
    reassess: ReassessPreview
    venue_count: int


class RubricUpdateBody(FrozenModel):
    levels_max: int
    dimensions: tuple[Dimension, ...]
    gates: tuple[Gate, ...]
    tiers: tuple[Tier, ...]
    provisional: Provisional
    exclusions: tuple[ExclusionRule, ...]
    bibliometrics: BibliometricsConfig


class SavedTopicRubric(FrozenModel):
    view: TopicRubricView
    semantic_changed: bool
    policy_changed: bool
    rescored: int


class VenueCatalogView(FrozenModel):
    total: int
    entries: tuple[VenueEntry, ...]


class VenueImportBody(FrozenModel):
    csv_text: str
    mode: VenueImportMode


class VenueImportResult(FrozenModel):
    imported: int
    total: int
    rescored: int
    view: VenueCatalogView


class RubricSettings(Protocol):
    def save_rubric(self, topic_id: str, body: RubricUpdateBody) -> SavedTopicRubric: ...
    def import_venues(self, body: VenueImportBody) -> VenueImportResult: ...
