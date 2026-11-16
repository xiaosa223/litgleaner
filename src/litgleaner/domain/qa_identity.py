from dataclasses import asdict

from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.qa import Question


def question_fingerprints(question: Question) -> frozenset[str]:
    data = asdict(question)
    current = stable_hash(data)
    data.pop("thread_id")
    return frozenset((current, stable_hash(data)))
