from dataclasses import asdict

from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.qa import Question


def question_fingerprints(question: Question) -> frozenset[str]:
    data = asdict(question)
    variants = [data]
    removable = ["thread_id"]
    if question.canvas_id is None:
        removable.append("canvas_id")
    if not question.attachments:
        removable.append("attachments")
    for key in removable:
        variants.extend(
            {name: value for name, value in item.items() if name != key} for item in tuple(variants)
        )
    return frozenset(stable_hash(item) for item in variants)
