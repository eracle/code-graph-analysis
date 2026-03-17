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


def _load_improver_deps():
    try:
        from .improver.features import extract_features, get_symbol_info
        from .improver.qualifier import BayesianQualifier
        from .improver.state import ImproverState, default_improver_path
        return extract_features, get_symbol_info, BayesianQualifier, ImproverState, default_improver_path
    except ImportError:
        print(
            "Error: Improver dependencies not installed. Install with:\n"
            "  pip install code-graph-analysis[improve]",
            file=sys.stderr,
        )
        sys.exit(1)


def _load_improver_state(args):
    _, _, _, ImproverState, default_improver_path = _load_improver_deps()
    path = default_improver_path()
    if not path.exists():
        print("Error: improver not initialized. Run 'improve init' first.", file=sys.stderr)
        sys.exit(1)
    return ImproverState.load(path), path


def cmd_improve_init(args: argparse.Namespace) -> None:
    extract_features, _, BayesianQualifier, ImproverState, default_improver_path = _load_improver_deps()
    repo_root = Path(getattr(args, "path", ".")).resolve()
    graph_path = Path(args.graph) if args.graph else _default_graph_path(repo_root)
    if not graph_path.exists():
        print(f"Error: graph not found at {graph_path}. Run 'analyze' first.", file=sys.stderr)
        sys.exit(1)

    graph = CodeGraph.load(graph_path)
    if getattr(args, "no_exclude", False):
        exclude = []
    else:
        exclude = getattr(args, "exclude", None)  # None = use defaults
    X, symbol_ids, feature_names = extract_features(
        graph, exclude_patterns=exclude, repo_root=repo_root,
    )
    qualifier = BayesianQualifier(X=X, feature_names=feature_names)
    state = ImproverState(
        qualifier=qualifier,
        symbol_ids=symbol_ids,
        feature_names=feature_names,
        graph_path=str(graph_path),
    )
    out = default_improver_path()
    state.save(out)
    print(f"Initialized: {len(symbol_ids)} symbols, {X.shape[1]} features.")
    print(f"State saved to {out}")


def cmd_improve_next(args: argparse.Namespace) -> None:
    _, get_symbol_info, _, _, _ = _load_improver_deps()
    state, state_path = _load_improver_state(args)

    count = getattr(args, "count", 1) or 1
    graph = CodeGraph.load(Path(state.graph_path))
    proba = state.qualifier.predict_proba()

    if count == 1:
        idx, strategy = state.qualifier.suggest_next()
        if idx < 0:
            print("All symbols have been reviewed.")
            return
        suggestions = [(idx, strategy)]
    else:
        suggestions = state.qualifier.suggest_next_batch(count)
        if suggestions and suggestions[0][0] < 0:
            print("All symbols have been reviewed.")
            return

    for i, (idx, strategy) in enumerate(suggestions):
        node_id = state.symbol_ids[idx]
        info = get_symbol_info(graph, node_id)
        p_str = f"{proba[idx]:.3f}" if proba is not None else "n/a"

        if i > 0:
            print()
        print(f"Strategy: {strategy}")
        print(f"Symbol:   {info['name']} ({info['kind']})")
        print(f"File:     {info['file_path']}:{info['start_line']}-{info['end_line']}")
        print(f"Fan-in:   {info['fan_in']}  Fan-out: {info['fan_out']}  LOC: {info['loc']}")
        print(f"P(needs improvement): {p_str}")
        print(f"ID:       {node_id}")


def cmd_improve_label(args: argparse.Namespace) -> None:
    _, _, _, _, default_improver_path = _load_improver_deps()
    state, state_path = _load_improver_state(args)

    # Resolve symbol: try as row index first, then as node ID
    try:
        idx = int(args.symbol_id)
        if idx < 0 or idx >= len(state.symbol_ids):
            print(f"Error: index {idx} out of range [0, {len(state.symbol_ids)}).", file=sys.stderr)
            sys.exit(1)
    except ValueError:
        idx = state.symbol_index(args.symbol_id)
        if idx is None:
            print(f"Error: symbol '{args.symbol_id}' not found.", file=sys.stderr)
            sys.exit(1)

    state.qualifier.add_label(idx, args.label)
    if args.reason:
        state.reasons[idx] = args.reason
    state.save(state_path)

    n_neg, n_pos = state.qualifier.class_counts
    print(f"Labeled: {state.symbol_ids[idx]}")
    print(f"Balance: {n_neg} negative, {n_pos} positive ({len(state.qualifier.labels)} total)")


def cmd_improve_status(args: argparse.Namespace) -> None:
    state, _ = _load_improver_state(args)
    total = len(state.symbol_ids)
    labeled = len(state.qualifier.labels)
    n_neg, n_pos = state.qualifier.class_counts
    mode = state.qualifier.current_mode
    pct = 100 * labeled / total if total else 0
    print(f"Symbols:  {total}")
    print(f"Reviewed: {labeled} ({pct:.1f}%)")
    print(f"Positive: {n_pos}  Negative: {n_neg}")
    print(f"Mode:     {mode}")


def cmd_improve_report(args: argparse.Namespace) -> None:
    _, get_symbol_info, _, _, _ = _load_improver_deps()
    state, _ = _load_improver_state(args)

    graph = CodeGraph.load(Path(state.graph_path))
    proba = state.qualifier.predict_proba()

    if proba is None:
        print("Not enough labels yet. Label at least 2 symbols (1 positive, 1 negative).")
        return

    ranked = sorted(range(len(proba)), key=lambda i: proba[i], reverse=True)
    top = ranked[: args.top]

    print(f"{'Rank':<5} {'P':>6} {'Label':>6} {'Kind':<12} {'Name':<30} {'File'}")
    print("-" * 90)
    for rank, idx in enumerate(top, 1):
        node_id = state.symbol_ids[idx]
        info = get_symbol_info(graph, node_id)
        label = state.qualifier.labels.get(idx)
        label_str = str(label) if label is not None else "-"
        print(f"{rank:<5} {proba[idx]:>6.3f} {label_str:>6} {info['kind']:<12} {info['name']:<30} {info['file_path']}:{info['start_line']}")
        if idx in state.reasons:
            print(f"      reason: {state.reasons[idx]}")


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

    # improve
    p_improve = subparsers.add_parser("improve", help="Bayesian active learning code improver")
    improve_sub = p_improve.add_subparsers(dest="improve_command", required=True)

    p_imp_init = improve_sub.add_parser("init", help="Initialize improver from code graph")
    p_imp_init.add_argument("--path", default=".", help="Path to repo root (default: .)")
    p_imp_init.add_argument("-g", "--graph", help="Path to graph pickle file")
    p_imp_init.add_argument("-e", "--exclude", action="append",
                            help="Regex pattern to exclude file paths (repeatable). "
                                 "Default excludes vendored/lib/minified files.")
    p_imp_init.add_argument("--no-exclude", action="store_true",
                            help="Disable default exclusion patterns")
    p_imp_init.set_defaults(func=cmd_improve_init)

    p_imp_next = improve_sub.add_parser("next", help="Get next symbol to review")
    p_imp_next.add_argument("-n", "--count", type=int, default=1,
                            help="Number of candidates to suggest (default: 1)")
    p_imp_next.add_argument("-g", "--graph", help="Path to graph pickle file")
    p_imp_next.set_defaults(func=cmd_improve_next)

    p_imp_label = improve_sub.add_parser("label", help="Label a symbol")
    p_imp_label.add_argument("symbol_id", help="Symbol node ID")
    p_imp_label.add_argument("label", type=int, choices=[0, 1], help="0=fine, 1=needs improvement")
    p_imp_label.add_argument("-r", "--reason", default="", help="Reason for the label")
    p_imp_label.add_argument("-g", "--graph", help="Path to graph pickle file")
    p_imp_label.set_defaults(func=cmd_improve_label)

    p_imp_status = improve_sub.add_parser("status", help="Show improver progress")
    p_imp_status.add_argument("-g", "--graph", help="Path to graph pickle file")
    p_imp_status.set_defaults(func=cmd_improve_status)

    p_imp_report = improve_sub.add_parser("report", help="Show ranked findings")
    p_imp_report.add_argument("-n", "--top", type=int, default=20, help="Show top N (default: 20)")
    p_imp_report.add_argument("-g", "--graph", help="Path to graph pickle file")
    p_imp_report.set_defaults(func=cmd_improve_report)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
