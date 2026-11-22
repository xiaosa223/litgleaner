from dataclasses import replace

import pytest

from litgleaner.domain.canvas import CanvasChecks, StoredEdge, StoredNode, checks


def _node(node_id, kind="note", tag=None, **kwargs):
    return StoredNode(
        node_id, "canvas", kind, 0, 0, kwargs.pop("created_at", "later"), "now", tag=tag, **kwargs
    )


def _edge(edge_id, source, target, kind, **kwargs):
    return StoredEdge(
        edge_id, "canvas", source, target, kind, kwargs.pop("created_at", "later"), "now", **kwargs
    )


def test_grounding_propagates_through_a_cycle_and_related_in_either_direction():
    nodes = [
        _node("paper", "paper"),
        _node("a", tag="conclusion"),
        _node("b", tag="conclusion"),
        _node("c", tag="conclusion"),
        _node("d", tag="conclusion"),
        _node("e", tag="conclusion"),
        _node("isolated-a", tag="conclusion"),
        _node("isolated-b", tag="conclusion"),
    ]
    edges = [
        _edge("1", "a", "paper", "related"),
        _edge("2", "a", "b", "support"),
        _edge("3", "b", "c", "cause"),
        _edge("4", "c", "a", "premise"),
        _edge("5", "d", "b", "related"),
        _edge("6", "d", "e", "example"),
        _edge("7", "isolated-a", "isolated-b", "related"),
        _edge("8", "isolated-b", "isolated-a", "support"),
    ]
    assert checks(reversed(nodes), reversed(edges)) == CanvasChecks(
        ("isolated-a", "isolated-b"), (), (), ()
    )


@pytest.mark.parametrize("kind", ["support", "cause", "premise", "example"])
def test_directed_evidence_points_toward_its_conclusion(kind):
    excerpt = _node("excerpt", "excerpt")
    note = _node("note", tag="conclusion")
    assert (
        checks([excerpt, note], [_edge("1", "excerpt", "note", kind)]).ungrounded_conclusions == ()
    )
    assert checks(
        [excerpt, note], [_edge("1", "note", "excerpt", kind)]
    ).ungrounded_conclusions == ("note",)


@pytest.mark.parametrize("kind", ["rebut", "contrast"])
def test_disagreement_connects_a_note_without_grounding_it(kind):
    nodes = [_node("paper", "paper"), _node("n", tag="conclusion")]
    result = checks(nodes, [_edge("edge", "paper", "n", kind)])
    assert result.ungrounded_conclusions == ("n",)
    assert result.lonely_notes == ()
    assert result.unanswered_rebuttals == (("edge",) if kind == "rebut" else ())


def test_deleted_items_do_not_count_as_evidence_connections_or_open_items():
    nodes = [
        _node("dead-paper", "paper", deleted_at="now"),
        _node("dead-note", tag="question", deleted_at="now"),
        _node("paper", "paper"),
        _node("a", tag="conclusion"),
        _node("b", tag="question"),
    ]
    edges = [
        _edge("1", "dead-paper", "a", "related"),
        _edge("2", "paper", "a", "support", deleted_at="now"),
        _edge("3", "dead-note", "b", "rebut"),
        _edge("4", "a", "b", "rebut", deleted_at="now"),
    ]
    assert checks(nodes, edges) == CanvasChecks(("a",), (), ("b",), ("a", "b"))


def test_results_sort_by_time_then_id_and_honor_response_state():
    questions = [
        _node("a", tag="question"),
        _node("c", tag="question", created_at="early"),
        _node("b", tag="question"),
        _node("resolved", tag="question", resolved=True),
    ]
    sources = [_node("paper", "paper"), _node("attached", "frame")]
    edges = [
        _edge("b", "paper", "attached", "rebut"),
        _edge("z", "attached", "paper", "rebut", created_at="early"),
        _edge("a", "attached", "resolved", "rebut"),
        _edge("answered", "resolved", "paper", "rebut", answered=True),
    ]
    conclusions = [replace(q, id=f"conclusion-{q.id}", tag="conclusion") for q in questions[:3]]
    assert checks([*questions, *sources, *conclusions], edges) == CanvasChecks(
        ("conclusion-c", "conclusion-a", "conclusion-b"),
        ("z", "a", "b"),
        ("c", "a", "b"),
        ("c", "conclusion-c", "a", "b", "conclusion-a", "conclusion-b"),
    )


def test_graph_can_traverse_a_full_canvas_without_recursion():
    nodes = [_node("paper", "paper")] + [_node(str(i), tag="conclusion") for i in range(999)]
    edges = [_edge(str(i), nodes[i].id, nodes[i + 1].id, "support") for i in range(len(nodes) - 1)]
    assert checks(nodes, edges) == CanvasChecks((), (), (), ())
