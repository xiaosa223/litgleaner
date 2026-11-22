from dataclasses import dataclass
from typing import Literal, Protocol

ANSWERER_MODEL_PATTERN = r"^[a-zA-Z0-9._:/@+-]+$"


@dataclass(frozen=True)
class AnswererModel:
    id: str
    label: str
    efforts: tuple[str, ...] = ()


@dataclass(frozen=True)
class AnswererSource:
    id: str
    kind: Literal["agent", "api"]
    name: str
    protocol: str | None
    models: tuple[AnswererModel, ...]
    default_model: str | None
    custom_model: bool
    demonstration: bool = False
    error: str | None = None


@dataclass(frozen=True)
class AnswererCurrent:
    source: str | None
    model: str | None
    effort: str | None


@dataclass(frozen=True)
class FavoriteRef:
    source: str
    model: str


@dataclass(frozen=True)
class AnswerersView:
    sources: tuple[AnswererSource, ...]
    current: AnswererCurrent
    favorites: tuple[FavoriteRef, ...]


class Answerers(Protocol):
    def answerers_view(self, *, refresh: bool = False) -> AnswerersView: ...
    def select_answerer(
        self, source: str, model: str | None, effort: str | None
    ) -> AnswerersView: ...
    def save_favorites(self, favorites: tuple[FavoriteRef, ...]) -> AnswerersView: ...
