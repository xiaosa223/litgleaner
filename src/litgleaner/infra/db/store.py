"""把各仓储组合成 Store。"""

from contextlib import AbstractContextManager
from typing import TYPE_CHECKING

from sqlalchemy import func, select, text

from litgleaner.infra.db.admission_repo import SqlAdmissionRepo
from litgleaner.infra.db.audit_repo import SqlAuditRepo
from litgleaner.infra.db.candidate_repo import SqlCandidateRepo
from litgleaner.infra.db.canvas_repo import SqlCanvasRepo
from litgleaner.infra.db.catalog_repo import SqlCatalogRepo
from litgleaner.infra.db.citation_repo import SqlCitationRepo
from litgleaner.infra.db.concept_link_repo import SqlConceptLinkRepo
from litgleaner.infra.db.correction_repo import SqlCorrectionRepo
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.embedding_repo import SqlEmbeddingRepo
from litgleaner.infra.db.export_repo import SqlExportRepo
from litgleaner.infra.db.feedback_repo import SqlFeedbackRepo
from litgleaner.infra.db.inbox_repo import SqlInboxRepo
from litgleaner.infra.db.jobs_repo import SqlJobRepo
from litgleaner.infra.db.judgments_repo import SqlJudgmentRepo
from litgleaner.infra.db.knowledge_repo import SqlKnowledgeRepo
from litgleaner.infra.db.learning_repo import SqlLearningRepo
from litgleaner.infra.db.library_sync_repo import SqlLibrarySyncRepo
from litgleaner.infra.db.memory_repo import SqlMemoryRepo
from litgleaner.infra.db.outline_repo import SqlOutlineRepo
from litgleaner.infra.db.outputs_repo import SqlOutputRepo
from litgleaner.infra.db.paper_mention_repo import SqlPaperMentionRepo
from litgleaner.infra.db.papers_repo import SqlPaperRepo
from litgleaner.infra.db.preferences_repo import SqlPreferenceRepo
from litgleaner.infra.db.principle_repo import SqlPrincipleRepo
from litgleaner.infra.db.public_review_repo import SqlPublicReviewRepo
from litgleaner.infra.db.qa_repo import SqlQARepo
from litgleaner.infra.db.reader_repo import SqlReaderRepo
from litgleaner.infra.db.reading_memory_repo import SqlReadingMemoryRepo
from litgleaner.infra.db.reading_route_repo import SqlReadingRouteRepo
from litgleaner.infra.db.reextract_repo import SqlReextractRepo
from litgleaner.infra.db.relation_repo import SqlRelationRepo
from litgleaner.infra.db.retention_repo import SqlRetentionRepo
from litgleaner.infra.db.runs_repo import SqlRunRepo
from litgleaner.infra.db.schema import (
    annotation,
    artifact,
    assessment,
    delivery,
    digest,
    extraction,
    feedback,
    fulltext,
    inbox,
    library_entry,
    llm_call,
    paper,
    reading_state,
    score,
    sighting,
    source_capture_attempt,
    source_capture_input,
    triage,
)
from litgleaner.infra.db.search_repo import SqlSearchRepo
from litgleaner.infra.db.source_capture_repo import SqlCaptureRepo
from litgleaner.infra.db.stale_repo import SqlStaleRepo
from litgleaner.infra.db.survey_repo import SqlSurveyRepo
from litgleaner.infra.db.topic_export_repo import SqlTopicExportRepo
from litgleaner.infra.db.topic_map_repo import SqlTopicMapRepo
from litgleaner.infra.db.translation_repo import SqlTranslationRepo
from litgleaner.infra.db.venue_repo import SqlVenueSnapshotRepo

if TYPE_CHECKING:
    from litgleaner.ports.export import ExportSnapshot, TopicExportQuery, TopicExportSnapshot
    from litgleaner.ports.memory import MemorySnapshot
    from litgleaner.ports.memory_candidates import CandidateSnapshot
    from litgleaner.ports.reading_memory import ReadingMemorySnapshot
    from litgleaner.ports.reextract import ReextractSnapshot
    from litgleaner.ports.stale import StaleSnapshot

_COUNTED = (
    paper,
    sighting,
    triage,
    fulltext,
    extraction,
    assessment,
    score,
    digest,
    delivery,
    feedback,
    library_entry,
    reading_state,
    annotation,
    inbox,
    source_capture_attempt,
    source_capture_input,
)


class SqlStore:
    def __init__(self, url: str, *, read_only: bool = False) -> None:
        self._db = Database(url, read_only=read_only)
        self._preferences = SqlPreferenceRepo(self._db)
        self._embeddings = SqlEmbeddingRepo(self._db)
        self._papers = SqlPaperRepo(self._db)
        self._judgments = SqlJudgmentRepo(self._db)
        self._outputs = SqlOutputRepo(self._db)
        self._feedback = SqlFeedbackRepo(self._db)
        self._jobs = SqlJobRepo(self._db)
        self._runs = SqlRunRepo(self._db)
        self._reader = SqlReaderRepo(self._db)
        self._translations = SqlTranslationRepo(self._db)
        self._inbox = SqlInboxRepo(self._db)
        self._canvases = SqlCanvasRepo(self._db)
        self._catalog = SqlCatalogRepo(self._db)
        self._search = SqlSearchRepo(self._db)
        self._source_captures = SqlCaptureRepo(self._db)
        self._qa = SqlQARepo(self._db)
        self._knowledge = SqlKnowledgeRepo(self._db)
        self._learning = SqlLearningRepo(self._db)
        self._mentions = SqlPaperMentionRepo(self._db)
        self._corrections = SqlCorrectionRepo(self._db)
        self._concept_links = SqlConceptLinkRepo(self._db)
        self._citations = SqlCitationRepo(self._db)
        self._reading_routes = SqlReadingRouteRepo(self._db)
        self._surveys = SqlSurveyRepo(self._db)
        self._topic_maps = SqlTopicMapRepo(self._db)
        self._topic_outlines = SqlOutlineRepo(self._db)
        self._admissions = SqlAdmissionRepo(self._db)
        self._relations = SqlRelationRepo(self._db)
        self._venues = SqlVenueSnapshotRepo(self._db)
        self.retention = SqlRetentionRepo(self._db)

    @property
    def preferences(self) -> SqlPreferenceRepo:
        return self._preferences

    @property
    def audit(self) -> SqlAuditRepo:
        return SqlAuditRepo(self._db)

    @property
    def principles(self) -> SqlPrincipleRepo:
        return SqlPrincipleRepo(self._db)

    @property
    def library_sync(self) -> SqlLibrarySyncRepo:
        return SqlLibrarySyncRepo(self._db)

    @property
    def public_reviews(self) -> SqlPublicReviewRepo:
        return SqlPublicReviewRepo(self._db)

    @property
    def papers(self) -> SqlPaperRepo:
        return self._papers

    @property
    def judgments(self) -> SqlJudgmentRepo:
        return self._judgments

    @property
    def outputs(self) -> SqlOutputRepo:
        return self._outputs

    @property
    def feedback(self) -> SqlFeedbackRepo:
        return self._feedback

    @property
    def jobs(self) -> SqlJobRepo:
        return self._jobs

    @property
    def runs(self) -> SqlRunRepo:
        return self._runs

    @property
    def reader(self) -> SqlReaderRepo:
        return self._reader

    @property
    def translations(self) -> SqlTranslationRepo:
        return self._translations

    @property
    def inbox(self) -> SqlInboxRepo:
        return self._inbox

    @property
    def catalog(self) -> SqlCatalogRepo:
        return self._catalog

    @property
    def search(self) -> SqlSearchRepo:
        return self._search

    @property
    def source_captures(self) -> SqlCaptureRepo:
        return self._source_captures

    @property
    def qa(self) -> SqlQARepo:
        return self._qa

    @property
    def knowledge(self) -> SqlKnowledgeRepo:
        return self._knowledge

    @property
    def learning(self) -> SqlLearningRepo:
        return self._learning

    @property
    def mentions(self) -> SqlPaperMentionRepo:
        return self._mentions

    @property
    def corrections(self) -> SqlCorrectionRepo:
        return self._corrections

    @property
    def concept_links(self) -> SqlConceptLinkRepo:
        return self._concept_links

    @property
    def citations(self) -> SqlCitationRepo:
        return self._citations

    @property
    def reading_routes(self) -> SqlReadingRouteRepo:
        return self._reading_routes

    @property
    def surveys(self) -> SqlSurveyRepo:
        return self._surveys

    @property
    def topic_maps(self) -> SqlTopicMapRepo:
        return self._topic_maps

    @property
    def topic_outlines(self) -> SqlOutlineRepo:
        return self._topic_outlines

    @property
    def canvases(self) -> SqlCanvasRepo:
        return self._canvases

    def atomic(self) -> AbstractContextManager[None]:
        return self._db.atomic()

    def export_snapshot(self) -> "ExportSnapshot":
        return SqlExportRepo(self._db).snapshot()

    def topic_export_snapshot(self, query: "TopicExportQuery") -> "TopicExportSnapshot":
        return SqlTopicExportRepo(self._db).snapshot(query)

    def stale_snapshot(self) -> "StaleSnapshot":
        return SqlStaleRepo(self._db).snapshot()

    def reextract_snapshot(self, paper_ids: tuple[str, ...] | None = None) -> "ReextractSnapshot":
        return SqlReextractRepo(self._db).snapshot(paper_ids)

    def reextract_revision(self, paper_ids: tuple[str, ...] | None = None) -> str:
        return SqlReextractRepo(self._db).revision(paper_ids)

    def memory_snapshot(self) -> "MemorySnapshot":
        return SqlMemoryRepo(self._db).snapshot()

    def reading_memory_snapshot(self, paper_id: str) -> "ReadingMemorySnapshot":
        return SqlReadingMemoryRepo(self._db).snapshot(paper_id)

    def memory_candidates_snapshot(
        self, paper_id: str, terms_limit: int = 32
    ) -> "CandidateSnapshot":
        return SqlCandidateRepo(self._db).snapshot(paper_id, terms_limit)

    @property
    def embeddings(self) -> SqlEmbeddingRepo:
        return self._embeddings

    @property
    def admissions(self) -> SqlAdmissionRepo:
        return self._admissions

    @property
    def relations(self) -> SqlRelationRepo:
        return self._relations

    @property
    def venues(self) -> SqlVenueSnapshotRepo:
        return self._venues

    def stats(self) -> dict[str, int]:
        counts = {
            table.name: int(self._db.fetch(select(func.count()).select_from(table))[0][0])
            for table in _COUNTED
        }
        counts.update(dict.fromkeys(("artifact_pdf", "artifact_doc", "artifact_parser_raw"), 0))
        statement = select(
            artifact.c.kind, func.count().label("total"), func.sum(artifact.c.size).label("bytes")
        ).group_by(artifact.c.kind)
        counts["artifact_bytes"] = 0
        for row in self._db.fetch(statement):
            counts[f"artifact_{row.kind}"] = int(row.total)
            counts[f"artifact_bytes:{row.kind}"] = int(row.bytes)
            counts["artifact_bytes"] += int(row.bytes)
        pages = int(self._db.fetch(text("PRAGMA page_count"))[0][0])
        page_size = int(self._db.fetch(text("PRAGMA page_size"))[0][0])
        counts["database_bytes"] = pages * page_size
        return counts

    def storage_counts(self) -> dict[str, int]:
        with self._db.read_snapshot():
            sources = self.papers.source_contribution()
            return {
                **self.stats(),
                **{f"source:{name}": count for name, count in sources.items()},
                "llm_calls": int(self._db.fetch(select(func.count()).select_from(llm_call))[0][0]),
            }

    def storage_schema_revision(self) -> str | None:
        rows = self._db.fetch(text("SELECT version_num FROM alembic_version"))
        return str(rows[0][0]) if len(rows) == 1 else None

    def dispose(self) -> None:
        self._db.dispose()
