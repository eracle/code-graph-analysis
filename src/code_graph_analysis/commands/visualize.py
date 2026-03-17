"""Interactive graph visualization using pyvis."""

import tempfile
import webbrowser
from pathlib import Path

from ..graph import CodeGraph

# Color palette per symbol kind
KIND_COLORS: dict[str, str] = {
    "File": "#6c757d",
    "Function": "#0d6efd",
    "Class": "#dc3545",
    "Method": "#198754",
    "Interface": "#6f42c1",
    "Struct": "#fd7e14",
    "Enum": "#20c997",
    "Module": "#0dcaf0",
    "Constructor": "#198754",
    "Trait": "#6f42c1",
    "Impl": "#fd7e14",
    "Namespace": "#0dcaf0",
    "Macro": "#ffc107",
    "Typedef": "#adb5bd",
    "Const": "#adb5bd",
    "Static": "#adb5bd",
}

EDGE_COLORS: dict[str, str] = {
    "CALLS": "#0d6efd",
    "DEFINES": "#6c757d",
    "EXTENDS": "#dc3545",
    "IMPLEMENTS": "#6f42c1",
    "IMPORTS": "#20c997",
    "HAS_METHOD": "#198754",
}


def visualize(
    graph: CodeGraph,
    output: Path | None = None,
    *,
    no_files: bool = False,
    no_defines: bool = False,
) -> Path:
    """Generate an interactive HTML visualization of the code graph."""
    try:
        from pyvis.network import Network
    except ImportError:
        raise SystemExit(
            "pyvis is required for visualization. Install it with:\n"
            "  pip install 'code-graph-analysis[viz]'"
        )

    net = Network(
        height="100vh",
        width="100%",
        directed=True,
        bgcolor="#1a1a2e",
        font_color="#e0e0e0",
        cdn_resources="remote",
    )

    nx_graph = graph._g

    # Add nodes
    for node_id, data in nx_graph.nodes(data=True):
        kind = data.get("kind", "Unknown")
        if no_files and kind == "File":
            continue

        name = data.get("name", node_id)
        file_path = data.get("file_path", "")
        start = data.get("start_line", "")
        end = data.get("end_line", "")

        location = f"{file_path}:{start}-{end}" if start and end else file_path
        title = f"<b>{name}</b><br>Kind: {kind}<br>{location}<br><small>{node_id}</small>"

        color = KIND_COLORS.get(kind, "#adb5bd")
        size = 25 if kind in ("Class", "Interface", "Struct", "Trait") else 15 if kind == "File" else 20

        net.add_node(
            node_id,
            label=name,
            title=title,
            color=color,
            size=size,
            group=kind,
        )

    # Add edges
    added_nodes = {n["id"] for n in net.nodes}
    for src, dst, data in nx_graph.edges(data=True):
        if src not in added_nodes or dst not in added_nodes:
            continue
        kind = data.get("kind", "Unknown")
        if no_defines and kind == "DEFINES":
            continue

        color = EDGE_COLORS.get(kind, "#adb5bd")
        net.add_edge(src, dst, title=kind, color=color, arrows="to")

    # Physics settings for readable layout
    net.set_options("""
    {
      "physics": {
        "forceAtlas2Based": {
          "gravitationalConstant": -80,
          "centralGravity": 0.01,
          "springLength": 120,
          "springConstant": 0.08,
          "damping": 0.4
        },
        "solver": "forceAtlas2Based",
        "stabilization": {
          "iterations": 150
        }
      },
      "interaction": {
        "hover": true,
        "tooltipDelay": 100,
        "navigationButtons": true,
        "keyboard": {
          "enabled": true
        }
      },
      "edges": {
        "smooth": {
          "type": "continuous"
        }
      }
    }
    """)

    if output is None:
        output = Path(tempfile.mktemp(suffix=".html", prefix="code-graph-"))

    net.save_graph(str(output))
    return output
