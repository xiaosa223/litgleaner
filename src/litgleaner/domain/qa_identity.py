from dataclasses import asdict

from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.qa import Question


def question_fingerprints(question: Question) -> frozenset[str]:
    data = asdict(question)
    current = stable_hash(data)
    without_thread = dict(data)
    without_thread.pop("thread_id", None)
    prints = {current, stable_hash(without_thread)}
    if not question.attachments:
        legacy = dict(data)
        legacy.pop("attachments", None)
        legacy_no_thread = dict(legacy)
        legacy_no_thread.pop("thread_id", None)
        prints.update((stable_hash(legacy), stable_hash(legacy_no_thread)))
    return frozenset(prints)
