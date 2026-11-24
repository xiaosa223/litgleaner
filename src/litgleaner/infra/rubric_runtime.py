from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from threading import RLock

from litgleaner.application import rubric_settings
from litgleaner.application.context import AppContext
from litgleaner.application.rubric_ops import rescore_topics
from litgleaner.application.topics import save_rubric_snapshot
from litgleaner.domain.venues import parse_venue_csv
from litgleaner.infra.journal_sets import build_venue_catalog
from litgleaner.infra.rubric_files import save_rubric_files
from litgleaner.infra.venue_files import import_venue_file
from litgleaner.ports.rubric_settings import (
    RubricUpdateBody,
    SavedTopicRubric,
    VenueImportBody,
    VenueImportResult,
)


class RubricRuntime:
    def __init__(
        self,
        directory: Path,
        lock: RLock,
        snapshot: Callable[[], AppContext],
        publish: Callable[[AppContext], None],
    ) -> None:
        self._directory = directory
        self._lock = lock
        self._snapshot = snapshot
        self._publish = publish

    def save_rubric(self, topic_id: str, body: RubricUpdateBody) -> SavedTopicRubric:
        with self._lock:
            ctx = self._snapshot()
            change = rubric_settings.prepare_change(ctx, topic_id, body)
            rubric, topic = change.rubric, change.topic
            save_rubric_files(
                self._directory, ctx.topics[topic_id], topic, rubric, ctx.rubrics.get(rubric.id)
            )
            ctx = replace(
                ctx,
                topics={**ctx.topics, topic.id: topic},
                rubrics={**ctx.rubrics, rubric.id: rubric},
            )
            self._publish(ctx)
            save_rubric_snapshot(ctx, rubric)
            rescored = (
                rescore_topics(ctx, (topic,))
                if change.policy_changed or change.semantic_changed
                else 0
            )
            return SavedTopicRubric(
                view=rubric_settings.view(ctx, topic_id),
                semantic_changed=change.semantic_changed,
                policy_changed=change.policy_changed,
                rescored=rescored,
            )

    def import_venues(self, body: VenueImportBody) -> VenueImportResult:
        incoming = parse_venue_csv(body.csv_text)
        with self._lock:
            before = self._snapshot()
            journals = import_venue_file(self._directory / "journals", incoming, body.mode)
            ctx = replace(
                before,
                venue_catalog=build_venue_catalog(journals),
                journal_sets={name: journal.issns for name, journal in journals.items()},
            )
            self._publish(ctx)
            changed = tuple(
                topic
                for topic in ctx.topics.values()
                if (rubric := ctx.rubrics[topic.rubric])
                and ctx.rubric_policy_hash(rubric) != before.rubric_policy_hash(rubric)
            )
            for rubric_id in {topic.rubric for topic in changed}:
                save_rubric_snapshot(ctx, ctx.rubrics[rubric_id])
            rescored = rescore_topics(ctx, changed)
            view = rubric_settings.venues(ctx)
            return VenueImportResult(
                imported=len(incoming), total=view.total, rescored=rescored, view=view
            )
