"""CLI entry point for code-graph-analysis."""

import argparse
import sys
from pathlib import Path

from .graph import DEFAULT_GRAPH_FILE, DEFAULT_STORAGE_DIR, CodeGraph


def _default_graph_path(repo_path: Path) -> Path:
    return repo_path.resolve() / DEFAULT_STORAGE_DIR / DEFAULT_GRAPH_FILE


def cmd_analyze(args: argparse.Namespace) -> None:
    from .analyzer import analyze

    repo = Path(args.path).resolve()
    if not repo.is_dir():
        print(f"Error: {repo} is not a directory", file=sys.stderr)
        sys.exit(1)

    output = Path(args.output) if args.output else _default_graph_path(repo)

    print(f"Analyzing {repo} ...", file=sys.stderr)
    graph = analyze(repo, verbose=args.verbose)
    graph.save(output)

    stats = graph.stats()
    print(f"Done. {stats['nodes']} nodes, {stats['edges']} edges.", file=sys.stderr)
    print(f"Graph saved to {output}", file=sys.stderr)


def cmd_impact(args: argparse.Namespace) -> None:
    from .commands.impact import format_impact, impact

    graph_path = Path(args.graph) if args.graph else _default_graph_path(Path("."))
    if not graph_path.exists():
        print(f"Error: graph not found at {graph_path}. Run 'analyze' first.", file=sys.stderr)
        sys.exit(1)

    graph = CodeGraph.load(graph_path)
    result = impact(graph, args.symbol, direction=args.direction, max_depth=args.depth)

    if result is None:
        print(f"Symbol '{args.symbol}' not found in graph.", file=sys.stderr)
        sys.exit(1)

    print(format_impact(result))


def cmd_context(args: argparse.Namespace) -> None:
    from .commands.context import context

    graph_path = Path(args.graph) if args.graph else _default_graph_path(Path("."))
    if not graph_path.exists():
        print(f"Error: graph not found at {graph_path}. Run 'analyze' first.", file=sys.stderr)
        sys.exit(1)

    graph = CodeGraph.load(graph_path)
    result = context(graph, args.symbol)

    if result is None:
        print(f"Symbol '{args.symbol}' not found in graph.", file=sys.stderr)
        sys.exit(1)

    print(result)


def cmd_visualize(args: argparse.Namespace) -> None:
    import webbrowser

    from .commands.visualize import visualize

    graph_path = Path(args.graph) if args.graph else _default_graph_path(Path("."))
    if not graph_path.exists():
        print(f"Error: graph not found at {graph_path}. Run 'analyze' first.", file=sys.stderr)
        sys.exit(1)

    graph = CodeGraph.load(graph_path)
    output = Path(args.output) if args.output else None

    html_path = visualize(graph, output, no_files=args.no_files, no_defines=args.no_defines)
    print(f"Graph visualization saved to {html_path}", file=sys.stderr)

    if not args.no_open:
        webbrowser.open(f"file://{html_path.resolve()}")


def cmd_mcp(args: argparse.Namespace) -> None:
    try:
        from .mcp_server import create_server
    except ImportError:
        print(
            "Error: MCP dependencies not installed. Install with:\n"
            "  pip install code-graph-analysis[mcp]",
            file=sys.stderr,
        )
        sys.exit(1)

    server = create_server(graph_path=args.graph)
    server.run()


def cmd_stats(args: argparse.Namespace) -> None:
    graph_path = Path(args.graph) if args.graph else _default_graph_path(Path("."))
    if not graph_path.exists():
        print(f"Error: graph not found at {graph_path}. Run 'analyze' first.", file=sys.stderr)
        sys.exit(1)

    graph = CodeGraph.load(graph_path)
    stats = graph.stats()
    print(f"Nodes: {stats['nodes']}")
    print(f"Edges: {stats['edges']}")
    print("\nBy kind:")
    for kind, count in sorted(stats["by_kind"].items(), key=lambda x: -x[1]):
        print(f"  {kind}: {count}")
    print("\nEdge types:")
    for kind, count in sorted(stats["edge_kinds"].items(), key=lambda x: -x[1]):
        print(f"  {kind}: {count}")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="code-graph-analysis",
        description="Build call graphs and analyze impact/blast radius of code changes.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # analyze
    p_analyze = subparsers.add_parser("analyze", help="Parse a codebase and build the call graph")
    p_analyze.add_argument("path", help="Path to the repository root")
    p_analyze.add_argument("-o", "--output", help="Output path for the graph pickle file")
    p_analyze.add_argument("-v", "--verbose", action="store_true", help="Show detailed progress")
    p_analyze.set_defaults(func=cmd_analyze)

    # impact
    p_impact = subparsers.add_parser("impact", help="Show blast radius of a symbol")
    p_impact.add_argument("symbol", help="Name of the symbol to analyze")
    p_impact.add_argument("-d", "--direction", choices=["upstream", "downstream"], default="upstream",
                          help="Direction of impact traversal (default: upstream)")
    p_impact.add_argument("--depth", type=int, default=3, help="Max traversal depth (default: 3)")
    p_impact.add_argument("-g", "--graph", help="Path to graph pickle file")
    p_impact.set_defaults(func=cmd_impact)

    # context
    p_context = subparsers.add_parser("context", help="Show 360-degree view of a symbol")
    p_context.add_argument("symbol", help="Name of the symbol to inspect")
    p_context.add_argument("-g", "--graph", help="Path to graph pickle file")
    p_context.set_defaults(func=cmd_context)

    # visualize
    p_viz = subparsers.add_parser("visualize", aliases=["viz"], help="Open interactive graph visualization")
    p_viz.add_argument("-g", "--graph", help="Path to graph pickle file")
    p_viz.add_argument("-o", "--output", help="Output HTML file path")
    p_viz.add_argument("--no-files", action="store_true", help="Hide File nodes to reduce clutter")
    p_viz.add_argument("--no-defines", action="store_true", help="Hide DEFINES edges to reduce clutter")
    p_viz.add_argument("--no-open", action="store_true", help="Don't auto-open in browser")
    p_viz.set_defaults(func=cmd_visualize)

    # stats
    p_stats = subparsers.add_parser("stats", help="Show graph statistics")
    p_stats.add_argument("-g", "--graph", help="Path to graph pickle file")
    p_stats.set_defaults(func=cmd_stats)

    # mcp
    p_mcp = subparsers.add_parser("mcp", help="Start MCP server (stdio)")
    p_mcp.add_argument("-g", "--graph", help="Path to graph pickle file")
    p_mcp.set_defaults(func=cmd_mcp)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
