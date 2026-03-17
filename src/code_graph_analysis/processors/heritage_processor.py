"""Resolve heritage (extends/implements) to graph edges."""

from ..graph import CodeGraph
from ..models import RelationKind
from ..parsing.extractor import RawHeritage
from ..resolution import ResolutionContext


def process_heritage(
    file_path: str,
    raw_heritage: list[RawHeritage],
    ctx: ResolutionContext,
    graph: CodeGraph,
) -> None:
    """Resolve heritage relationships and add EXTENDS/IMPLEMENTS edges."""
    for h in raw_heritage:
        # Resolve child class
        child = ctx.resolve(h.class_name, file_path)
        if child is None:
            continue

        # Resolve parent class/interface
        parent = ctx.resolve(h.parent_name, file_path)
        if parent is None:
            continue

        kind = RelationKind.EXTENDS if h.kind == "extends" else RelationKind.IMPLEMENTS
        graph.add_relationship(child.node_id, parent.node_id, kind)
