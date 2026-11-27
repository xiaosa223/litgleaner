from litgleaner.application.embeddings import VectorProjection
from litgleaner.application.search_hybrid import _combine, _lexical
from litgleaner.ports.search import SearchCandidate, SearchHit, SearchSnapshot


def test_canvas_identity_survives_lexical_fallback_and_hybrid_projection():
    candidate = SearchCandidate(
        "canvas",
        "node:n",
        "",
        "Question",
        "Note",
        None,
        "user",
        -1,
        canvas_id="canvas-id",
    )
    snapshot = SearchSnapshot((candidate,), ("note",), None)
    lexical = _lexical(snapshot, 20, "hash", ())
    hybrid, _signals = _combine(snapshot, VectorProjection(None, {}, {}, ()), (), 20)
    assert lexical.hits == hybrid
    assert hybrid[0].canvas_id == "canvas-id"


def test_existing_positional_search_constructors_remain_compatible():
    hit = SearchHit("paper", "p", "p", "Title", "Text", None, "author")
    candidate = SearchCandidate("paper", "p", "p", "Title", "Text", None, "author", -1)
    assert hit.canvas_id is None and candidate.canvas_id is None
    assert candidate.bm25 == -1
