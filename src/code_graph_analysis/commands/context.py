"""Context command — 360-degree view of a symbol."""

from ..graph import CodeGraph


def context(graph: CodeGraph, symbol_name: str) -> str | None:
    """Show callers, callees, and location of a symbol."""
    node_ids = graph.find_by_name(symbol_name)
    if not node_ids:
        return None

    target_id = node_ids[0]
    target = graph.get_node(target_id)
    if target is None:
        return None

    callers = graph.predecessors(target_id)
    callees = graph.successors(target_id)

    lines = [
        f"Symbol: {target['name']} ({target['kind']}) @ {target['file_path']}:{target['start_line']}-{target['end_line']}",
        "",
    ]

    lines.append(f"Callers ({len(callers)}):")
    if callers:
        for nid, edge_data in callers:
            node = graph.get_node(nid)
            if node:
                lines.append(f"  {node['name']} ({node['kind']}) @ {node['file_path']}  [{edge_data.get('kind', '?')}]")
    else:
        lines.append("  (none)")

    lines.append("")
    lines.append(f"Callees ({len(callees)}):")
    if callees:
        for nid, edge_data in callees:
            node = graph.get_node(nid)
            if node:
                lines.append(f"  {node['name']} ({node['kind']}) @ {node['file_path']}  [{edge_data.get('kind', '?')}]")
    else:
        lines.append("  (none)")

    return "\n".join(lines)
