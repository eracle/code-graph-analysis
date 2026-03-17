"""Impact analysis — BFS traversal to find blast radius of a symbol."""

from dataclasses import dataclass

from ..graph import CodeGraph


@dataclass
class ImpactEntry:
    id: str
    name: str
    kind: str
    file_path: str
    relation: str
    depth: int


@dataclass
class ImpactResult:
    target_id: str
    target_name: str
    target_kind: str
    target_file: str
    direction: str
    risk: str
    by_depth: dict[int, list[ImpactEntry]]
    total: int


def compute_risk(direct_count: int, total: int) -> str:
    if direct_count >= 30 or total >= 200:
        return "CRITICAL"
    if direct_count >= 15 or total >= 100:
        return "HIGH"
    if direct_count >= 5 or total >= 30:
        return "MEDIUM"
    return "LOW"


def impact(
    graph: CodeGraph,
    symbol_name: str,
    direction: str = "upstream",
    max_depth: int = 3,
) -> ImpactResult | None:
    """Walk the graph upstream or downstream from a symbol to find its blast radius."""
    node_ids = graph.find_by_name(symbol_name)
    if not node_ids:
        return None

    target_id = node_ids[0]
    target = graph.get_node(target_id)
    if target is None:
        return None

    visited: set[str] = {target_id}
    frontier = [target_id]
    by_depth: dict[int, list[ImpactEntry]] = {}

    for depth in range(1, max_depth + 1):
        next_frontier: list[str] = []
        depth_entries: list[ImpactEntry] = []

        for node_id in frontier:
            if direction == "upstream":
                neighbors = graph.predecessors(node_id)
            else:
                neighbors = graph.successors(node_id)

            for neighbor_id, edge_data in neighbors:
                if neighbor_id in visited:
                    continue
                visited.add(neighbor_id)
                next_frontier.append(neighbor_id)

                node_data = graph.get_node(neighbor_id)
                if node_data:
                    depth_entries.append(ImpactEntry(
                        id=neighbor_id,
                        name=node_data["name"],
                        kind=node_data["kind"],
                        file_path=node_data["file_path"],
                        relation=edge_data.get("kind", "?"),
                        depth=depth,
                    ))

        if depth_entries:
            by_depth[depth] = depth_entries
        frontier = next_frontier
        if not frontier:
            break

    total = sum(len(v) for v in by_depth.values())
    direct_count = len(by_depth.get(1, []))
    risk = compute_risk(direct_count, total)

    return ImpactResult(
        target_id=target_id,
        target_name=target["name"],
        target_kind=target["kind"],
        target_file=target["file_path"],
        direction=direction,
        risk=risk,
        by_depth=by_depth,
        total=total,
    )


DEPTH_LABELS = {
    1: "WILL BREAK (direct dependents)",
    2: "LIKELY AFFECTED (indirect)",
    3: "MAY NEED TESTING (transitive)",
}


def format_impact(result: ImpactResult) -> str:
    """Format impact result as human-readable text."""
    lines = [
        f"Target: {result.target_name} ({result.target_kind}) @ {result.target_file}",
        "",
        f"Direction: {result.direction}",
        f"Risk: {result.risk} ({len(result.by_depth.get(1, []))} direct, {result.total} total)",
        "",
    ]

    for depth in sorted(result.by_depth.keys()):
        label = DEPTH_LABELS.get(depth, f"depth={depth}")
        entries = result.by_depth[depth]
        lines.append(f"d={depth} -- {label}:")
        for e in entries:
            lines.append(f"  {e.name} ({e.kind}) @ {e.file_path}  [{e.relation}]")
        lines.append("")

    if not result.by_depth:
        lines.append("No impacted symbols found.")

    return "\n".join(lines)
