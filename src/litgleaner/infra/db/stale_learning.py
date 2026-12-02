import json
from collections.abc import Sequence
from typing import Any

from sqlalchemy import CompoundSelect, Row, Table, func, literal_column, select, union_all

from litgleaner.domain.concept_links import ConceptDecision, MergeCandidate
from litgleaner.domain.guidance import Evaluation, Guide
from litgleaner.domain.knowledge import Concept, ConceptOccurrence
from litgleaner.domain.mastery import MasteryEvent
from litgleaner.infra.db.schema import (
    answer_evaluation,
    concept,
    concept_decision,
    concept_merge_candidate,
    concept_occurrence,
    explanation,
    job,
    mastery_event,
)
from litgleaner.ports.stale import StaleLearning, StalePrinciple


def _columns(table: Table) -> list[Any]:
    columns: list[Any] = []
    for column in table.columns:
        columns.extend((literal_column(f"'{column.name}'"), column))
    return columns


def diagnosis_inputs() -> CompoundSelect[Any]:
    guides = select(explanation.c.data).where(explanation.c.kind == literal_column("'guide'"))
    evaluations = select(answer_evaluation.c.data)
    has_learning = guides.exists() | evaluations.exists()
    return union_all(
        select(
            job.c.stage.label("kind"), job.c.key.label("key"), job.c.payload.label("payload")
        ).where(
            (job.c.stage == "ask")
            | (
                (job.c.stage == literal_column("'evaluate'"))
                & (job.c.status == literal_column("'done'"))
                & evaluations.exists()
            )
        ),
        select(literal_column("'guide'"), explanation.c.id, explanation.c.data).where(
            explanation.c.kind == literal_column("'guide'")
        ),
        select(
            literal_column("'principle'"),
            explanation.c.id,
            func.json_object(
                literal_column("'id'"),
                explanation.c.id,
                literal_column("'paper_id'"),
                explanation.c.paper_id,
                literal_column("'fingerprint'"),
                explanation.c.fingerprint,
                literal_column("'reading_language'"),
                explanation.c.reading_language,
            ),
        ).where(explanation.c.kind == literal_column("'principle'")),
        select(literal_column("'evaluation'"), answer_evaluation.c.id, answer_evaluation.c.data),
        *(
            select(
                literal_column(f"'{table.name}'"),
                literal_column("''"),
                func.json_object(*_columns(table)),
            ).where(has_learning)
            for table in (
                concept,
                concept_occurrence,
                mastery_event,
                concept_merge_candidate,
                concept_decision,
            )
        ),
    ).order_by("kind", "key")


def _occurrence(data: dict[str, Any]) -> ConceptOccurrence:
    data["bbox"] = tuple(json.loads(data["bbox"])) if data["bbox"] else None
    data["verified"] = bool(data["verified"])
    return ConceptOccurrence(**data)


def learning_snapshot(rows: Sequence[Row[Any]]) -> StaleLearning:
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row.kind == "ask":
            continue
        try:
            data = json.loads(row.payload)
        except json.JSONDecodeError:
            if row.kind == "evaluate":
                continue
            raise
        if isinstance(data, dict):
            groups.setdefault(row.kind, []).append(data)
    return StaleLearning(
        guides=tuple(Guide.model_validate(data) for data in groups.get("guide", ())),
        evaluations=tuple(Evaluation.model_validate(data) for data in groups.get("evaluation", ())),
        concepts=tuple(Concept(**data) for data in groups.get("concept", ())),
        occurrences=tuple(_occurrence(data) for data in groups.get("concept_occurrence", ())),
        events=tuple(MasteryEvent(**data) for data in groups.get("mastery_event", ())),
        merges=tuple(MergeCandidate(**data) for data in groups.get("concept_merge_candidate", ())),
        decisions=tuple(ConceptDecision(**data) for data in groups.get("concept_decision", ())),
        evaluation_jobs=tuple(groups.get("evaluate", ())),
        principles=tuple(StalePrinciple(**data) for data in groups.get("principle", ())),
    )
