"""MCP server exposing code-graph-analysis tools over stdio."""

from __future__ import annotations

import os
import time
from pathlib import Path

from .graph import DEFAULT_GRAPH_FILE, DEFAULT_STORAGE_DIR, CodeGraph
from .models import RelationKind, SymbolKind

_graph: CodeGraph | None = None
_graph_path: Path | None = None


def _resolve_graph_path(graph_path: str | None = None) -> Path:
    if graph_path:
        return Path(graph_path)
    return Path.cwd() / DEFAULT_STORAGE_DIR / DEFAULT_GRAPH_FILE


def _load_graph(graph_path: str | None = None) -> CodeGraph:
    global _graph, _graph_path
    path = _resolve_graph_path(graph_path)
    if _graph is not None and _graph_path == path:
        return _graph
    if not path.exists():
        raise FileNotFoundError(f"Graph not found at {path}. Run 'analyze' first.")
    _graph = CodeGraph.load(path)
    _graph_path = path
    return _graph


def _reset_graph() -> None:
    global _graph, _graph_path
    _graph = None
    _graph_path = None


def _error(message: str, hint: str | None = None) -> dict:
    result = {"error": message}
    if hint:
        result["hint"] = hint
    return result


def _node_to_dict(node_id: str, data: dict) -> dict:
    return {
        "id": node_id,
        "name": data.get("name", ""),
        "kind": data.get("kind", ""),
        "file_path": data.get("file_path", ""),
        "start_line": data.get("start_line"),
        "end_line": data.get("end_line"),
    }


def create_server(graph_path: str | None = None):
    """Create and return a FastMCP server instance."""
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("code-graph-analysis")
    _default_path = graph_path

    @mcp.tool()
    def analyze(path: str = ".") -> dict:
        """Analyze a codebase and build the call graph.

        Args:
            path: Path to the repository root (default: current directory).
        """
        from .analyzer import analyze as do_analyze

        try:
            repo = Path(path).resolve()
            if not repo.is_dir():
                return _error(f"{repo} is not a directory")

            graph = do_analyze(repo)
            out = _resolve_graph_path(_default_path)
            graph.save(out)
            _reset_graph()

            stats = graph.stats()
            return {
                "status": "ok",
                "nodes": stats["nodes"],
                "edges": stats["edges"],
                "path": str(out),
                "hint": "Use 'graph_stats' for detailed breakdown or 'search' to find symbols.",
            }
        except Exception as e:
            return _error(str(e), hint="Check that the path is a valid repository.")

    @mcp.tool()
    def impact_analysis(
        symbol: str,
        direction: str = "upstream",
        max_depth: int = 3,
    ) -> dict:
        """Show blast radius of a symbol — who calls it and what breaks if it changes.

        Args:
            symbol: Name of the symbol to analyze.
            direction: 'upstream' (callers) or 'downstream' (callees).
            max_depth: How many hops to traverse (1-5, default 3).
        """
        from .commands.impact import impact

        try:
            graph = _load_graph(_default_path)
        except FileNotFoundError as e:
            return _error(str(e), hint="Run 'analyze' tool first to build the graph.")

        result = impact(graph, symbol, direction=direction, max_depth=max_depth)
        if result is None:
            return _error(
                f"Symbol '{symbol}' not found in graph.",
                hint="Use 'search' to find the correct symbol name.",
            )

        by_depth_serialized = {}
        for depth, entries in result.by_depth.items():
            by_depth_serialized[depth] = [
                {
                    "id": e.id,
                    "name": e.name,
                    "kind": e.kind,
                    "file_path": e.file_path,
                    "relation": e.relation,
                    "depth": e.depth,
                }
                for e in entries
            ]

        return {
            "target": {
                "id": result.target_id,
                "name": result.target_name,
                "kind": result.target_kind,
                "file": result.target_file,
            },
            "direction": result.direction,
            "risk": result.risk,
            "total": result.total,
            "by_depth": by_depth_serialized,
            "hint": "d=1 are direct dependents that WILL BREAK. Check 'symbol_context' for details on any listed symbol.",
        }

    @mcp.tool()
    def symbol_context(symbol: str) -> dict:
        """Get a 360-degree view of a symbol: callers, callees, and location.

        Args:
            symbol: Name of the symbol to inspect.
        """
        try:
            graph = _load_graph(_default_path)
        except FileNotFoundError as e:
            return _error(str(e), hint="Run 'analyze' tool first to build the graph.")

        node_ids = graph.find_by_name(symbol)
        if not node_ids:
            return _error(
                f"Symbol '{symbol}' not found in graph.",
                hint="Use 'search' to find the correct symbol name.",
            )

        target_id = node_ids[0]
        target = graph.get_node(target_id)

        callers = []
        for nid, edge_data in graph.predecessors(target_id):
            node = graph.get_node(nid)
            if node:
                callers.append({
                    **_node_to_dict(nid, node),
                    "relation": edge_data.get("kind", "?"),
                })

        callees = []
        for nid, edge_data in graph.successors(target_id):
            node = graph.get_node(nid)
            if node:
                callees.append({
                    **_node_to_dict(nid, node),
                    "relation": edge_data.get("kind", "?"),
                })

        return {
            "symbol": _node_to_dict(target_id, target),
            "callers": callers,
            "callees": callees,
            "hint": "Use 'impact_analysis' to see the full blast radius beyond direct callers.",
        }

    @mcp.tool()
    def search(pattern: str, limit: int = 50) -> dict:
        """Search for symbols by name (case-insensitive substring match).

        Args:
            pattern: Substring to search for in symbol names.
            limit: Maximum number of results (default 50).
        """
        try:
            graph = _load_graph(_default_path)
        except FileNotFoundError as e:
            return _error(str(e), hint="Run 'analyze' tool first to build the graph.")

        results = graph.search_by_name(pattern, limit=limit + 1)
        truncated = len(results) > limit
        if truncated:
            results = results[:limit]

        return {
            "query": pattern,
            "count": len(results),
            "truncated": truncated,
            "results": [_node_to_dict(nid, data) for nid, data in results],
            "hint": "Use 'symbol_context' or 'impact_analysis' on any result for deeper analysis.",
        }

    @mcp.tool()
    def graph_stats() -> dict:
        """Show statistics about the current code graph (node/edge counts by kind)."""
        try:
            graph = _load_graph(_default_path)
        except FileNotFoundError as e:
            return _error(str(e), hint="Run 'analyze' tool first to build the graph.")

        stats = graph.stats()
        return {
            **stats,
            "hint": "Use 'search' to find specific symbols or 'impact_analysis' to check blast radius.",
        }

    # --- Improver tools ---

    def _load_improver_state():
        from .improver.state import ImproverState, default_improver_path
        path = default_improver_path()
        if not path.exists():
            raise FileNotFoundError("Improver not initialized. Run 'improve_init' first.")
        return ImproverState.load(path), path

    @mcp.tool()
    def improve_init(path: str = ".") -> dict:
        """Initialize the active learning code improver. Extracts features from the code graph and sets up the GP model.

        Args:
            path: Path to repo root (default: current directory).
        """
        try:
            from .improver.features import extract_features
            from .improver.qualifier import BayesianQualifier
            from .improver.state import ImproverState, default_improver_path

            repo_root = Path(path).resolve()
            graph = _load_graph(_default_path)
            X, symbol_ids, feature_names = extract_features(
                graph, repo_root=repo_root,
            )
            qualifier = BayesianQualifier(X=X, feature_names=feature_names)
            graph_path = _resolve_graph_path(_default_path)
            state = ImproverState(
                qualifier=qualifier,
                symbol_ids=symbol_ids,
                feature_names=feature_names,
                graph_path=str(graph_path),
            )
            out = default_improver_path()
            state.save(out)
            return {
                "status": "ok",
                "symbols": len(symbol_ids),
                "features": X.shape[1],
                "hint": "Use 'improve_next' to get the first symbol to review.",
            }
        except ImportError:
            return _error(
                "Improver dependencies not installed.",
                hint="Run: pip install code-graph-analysis[improve]",
            )
        except Exception as e:
            return _error(str(e))

    @mcp.tool()
    def improve_next(count: int = 1) -> dict:
        """Get the next symbol(s) the GP model recommends for review.

        Args:
            count: Number of candidates to suggest (default: 1).
        """
        try:
            from .improver.features import get_symbol_info

            state, _ = _load_improver_state()
            graph = _load_graph(_default_path)
            proba = state.qualifier.predict_proba()

            if count <= 1:
                idx, strategy = state.qualifier.suggest_next()
                if idx < 0:
                    return {"status": "exhausted", "hint": "All symbols reviewed. Use 'improve_report'."}
                suggestions = [(idx, strategy)]
            else:
                suggestions = state.qualifier.suggest_next_batch(count)
                if suggestions and suggestions[0][0] < 0:
                    return {"status": "exhausted", "hint": "All symbols reviewed. Use 'improve_report'."}

            candidates = []
            for idx, strategy in suggestions:
                node_id = state.symbol_ids[idx]
                info = get_symbol_info(graph, node_id)
                p_val = float(proba[idx]) if proba is not None else None
                candidates.append({
                    "symbol": info,
                    "predicted_probability": p_val,
                    "mode": strategy,
                })

            if len(candidates) == 1:
                return {
                    **candidates[0],
                    "hint": "Read the source code, then use 'improve_label' with your judgment.",
                }
            return {
                "candidates": candidates,
                "hint": "Read the source code for each, then use 'improve_label' with your judgment.",
            }
        except FileNotFoundError as e:
            return _error(str(e), hint="Run 'improve_init' first.")
        except Exception as e:
            return _error(str(e))

    @mcp.tool()
    def improve_label(symbol_id: str, label: int, reason: str = "") -> dict:
        """Label a symbol after reviewing it.

        Args:
            symbol_id: The symbol node ID (from improve_next output).
            label: 0 = code is fine, 1 = needs improvement.
            reason: Why you gave this label.
        """
        try:
            state, state_path = _load_improver_state()

            idx = state.symbol_index(symbol_id)
            if idx is None:
                return _error(f"Symbol '{symbol_id}' not found in improver state.")

            state.qualifier.add_label(idx, label)
            if reason:
                state.reasons[idx] = reason
            state.save(state_path)

            n_neg, n_pos = state.qualifier.class_counts
            return {
                "status": "ok",
                "symbol": symbol_id,
                "label": label,
                "balance": {"negative": n_neg, "positive": n_pos},
                "total_labeled": len(state.qualifier.labels),
                "hint": "Use 'improve_next' for the next candidate.",
            }
        except FileNotFoundError as e:
            return _error(str(e), hint="Run 'improve_init' first.")
        except Exception as e:
            return _error(str(e))

    @mcp.tool()
    def improve_status() -> dict:
        """Show active learning progress: how many symbols reviewed, class balance, current mode."""
        try:
            state, _ = _load_improver_state()
            total = len(state.symbol_ids)
            labeled = len(state.qualifier.labels)
            n_neg, n_pos = state.qualifier.class_counts
            mode = state.qualifier.current_mode
            return {
                "total_symbols": total,
                "labeled": labeled,
                "positive": n_pos,
                "negative": n_neg,
                "progress_pct": round(100 * labeled / total, 1) if total else 0,
                "mode": mode,
                "hint": "Use 'improve_next' to continue or 'improve_report' to see rankings.",
            }
        except FileNotFoundError as e:
            return _error(str(e), hint="Run 'improve_init' first.")
        except Exception as e:
            return _error(str(e))

    @mcp.tool()
    def improve_report(top: int = 20) -> dict:
        """Show symbols ranked by predicted probability of needing improvement.

        Args:
            top: Number of top candidates to return (default: 20).
        """
        try:
            from .improver.features import get_symbol_info

            state, _ = _load_improver_state()
            graph = _load_graph(_default_path)
            proba = state.qualifier.predict_proba()

            if proba is None:
                return _error(
                    "Not enough labels. Need at least 1 positive and 1 negative.",
                    hint="Use 'improve_next' and 'improve_label' to add more labels.",
                )

            ranked = sorted(range(len(proba)), key=lambda i: proba[i], reverse=True)[:top]
            rankings = []
            for rank, idx in enumerate(ranked, 1):
                node_id = state.symbol_ids[idx]
                info = get_symbol_info(graph, node_id)
                entry = {
                    "rank": rank,
                    "probability": round(float(proba[idx]), 4),
                    **info,
                    "labeled": idx in state.qualifier.labels,
                }
                if idx in state.qualifier.labels:
                    entry["label"] = state.qualifier.labels[idx]
                if idx in state.reasons:
                    entry["reason"] = state.reasons[idx]
                rankings.append(entry)

            return {
                "rankings": rankings,
                "hint": "Symbols at the top are most likely to need improvement.",
            }
        except FileNotFoundError as e:
            return _error(str(e), hint="Run 'improve_init' first.")
        except Exception as e:
            return _error(str(e))

    @mcp.resource("code-graph://overview")
    def overview() -> str:
        """Graph status: path, last modified, and basic stats."""
        path = _resolve_graph_path(_default_path)
        if not path.exists():
            return "No graph found. Run 'analyze' to build one."

        mtime = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(path.stat().st_mtime))
        try:
            graph = _load_graph(_default_path)
            stats = graph.stats()
            return (
                f"Graph path: {path}\n"
                f"Last modified: {mtime}\n"
                f"Nodes: {stats['nodes']}\n"
                f"Edges: {stats['edges']}\n"
                f"Symbol kinds: {', '.join(sorted(stats['by_kind'].keys()))}\n"
                f"Edge types: {', '.join(sorted(stats['edge_kinds'].keys()))}"
            )
        except Exception as e:
            return f"Graph path: {path}\nLast modified: {mtime}\nError loading: {e}"

    @mcp.resource("code-graph://schema")
    def schema() -> str:
        """Symbol and relation kind enum values used in the graph."""
        symbol_kinds = [f"  {k.name} = {k.value!r}" for k in SymbolKind]
        relation_kinds = [f"  {k.name} = {k.value!r}" for k in RelationKind]
        return (
            "SymbolKind:\n" + "\n".join(symbol_kinds) + "\n\n"
            "RelationKind:\n" + "\n".join(relation_kinds)
        )

    return mcp
