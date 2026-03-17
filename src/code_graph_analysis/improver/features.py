"""Extract feature vectors from a CodeGraph (Tier 1 graph + Tier 2 source + Tier 3 git)."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import networkx as nx

from ..graph import CodeGraph
from ..models import SymbolKind
from .source_metrics import SOURCE_METRIC_NAMES, extract_all_source_metrics
from .git_metrics import GIT_METRIC_NAMES, extract_git_metrics

# Kinds we actually want to review (callable/structural code, not File nodes)
_SKIP_KINDS = {SymbolKind.FILE.value}

# Deterministic ordering of symbol kinds for one-hot encoding
_KIND_ORDER = sorted(k.value for k in SymbolKind if k.value not in _SKIP_KINDS)
_KIND_INDEX = {k: i for i, k in enumerate(_KIND_ORDER)}

# Default path patterns to exclude (vendored/third-party/minified code)
DEFAULT_EXCLUDE_PATTERNS = [
    r"(^|/)lib/",
    r"(^|/)vendor/",
    r"(^|/)node_modules/",
    r"(^|/)third[_-]?party/",
    r"\.min\.(js|css)$",
    r"(^|/)dist/",
    r"(^|/)build/",
]


def _should_exclude(file_path: str, exclude_patterns: list[str]) -> bool:
    return any(re.search(p, file_path) for p in exclude_patterns)


def extract_features(
    graph: CodeGraph,
    exclude_patterns: list[str] | None = None,
    repo_root: Path | None = None,
) -> tuple[np.ndarray, list[str], list[str]]:
    """Build a feature matrix from graph + source + git metrics.

    Args:
        graph: The code graph to extract features from.
        exclude_patterns: Regex patterns to exclude file paths. Uses sensible
            defaults (vendored libs, minified files) if None. Pass [] to
            include everything.
        repo_root: Repository root for reading source files and git history.
            Defaults to cwd.

    Returns:
        features: ndarray of shape (n_symbols, n_features)
        symbol_ids: list mapping row index to node ID
        feature_names: list of column names
    """
    if exclude_patterns is None:
        exclude_patterns = DEFAULT_EXCLUDE_PATTERNS

    g: nx.DiGraph = graph._g

    # Collect reviewable nodes (skip File kind and excluded paths)
    nodes = [
        (nid, data)
        for nid, data in g.nodes(data=True)
        if data.get("kind") not in _SKIP_KINDS
        and not _should_exclude(data.get("file_path", ""), exclude_patterns)
    ]
    if not nodes:
        return np.empty((0, 0)), [], []

    symbol_ids = [nid for nid, _ in nodes]

    # Graph-wide metrics (computed once)
    pagerank = nx.pagerank(g)
    betweenness = nx.betweenness_centrality(g)
    clustering = nx.clustering(g.to_undirected())

    # Tier 2: source metrics
    source_metrics = extract_all_source_metrics(nodes, repo_root=repo_root)

    # Tier 3: git metrics (per file, shared across symbols in same file)
    file_paths = list({data.get("file_path", "") for _, data in nodes if data.get("file_path")})
    git_metrics = extract_git_metrics(file_paths, repo_root=repo_root)

    # Build feature rows
    numeric_names = [
        "fan_in", "fan_out", "fan_ratio", "is_leaf", "is_root",
        "loc", "pagerank", "betweenness", "clustering_coeff",
    ]
    feature_names = (
        numeric_names + SOURCE_METRIC_NAMES + GIT_METRIC_NAMES
        + [f"kind_{k}" for k in _KIND_ORDER]
    )
    n_kind = len(_KIND_ORDER)

    rows = []
    for nid, data in nodes:
        fan_in = g.in_degree(nid)
        fan_out = g.out_degree(nid)
        start = data.get("start_line") or 0
        end = data.get("end_line") or 0
        loc = max(end - start, 0)

        numeric = [
            fan_in,
            fan_out,
            fan_in / (fan_out + 1),
            1.0 if fan_out == 0 else 0.0,
            1.0 if fan_in == 0 else 0.0,
            loc,
            pagerank.get(nid, 0.0),
            betweenness.get(nid, 0.0),
            clustering.get(nid, 0.0),
        ]

        # Tier 2: source metrics for this symbol
        sm = source_metrics.get(nid, {})
        source_vals = [sm.get(name, 0) for name in SOURCE_METRIC_NAMES]

        # Tier 3: git metrics for this symbol's file
        fp = data.get("file_path", "")
        gm = git_metrics.get(fp, {})
        git_vals = [gm.get(name, 0) for name in GIT_METRIC_NAMES]

        kind_onehot = [0.0] * n_kind
        kind_val = data.get("kind", "")
        if kind_val in _KIND_INDEX:
            kind_onehot[_KIND_INDEX[kind_val]] = 1.0

        rows.append(numeric + source_vals + git_vals + kind_onehot)

    return np.array(rows, dtype=np.float64), symbol_ids, feature_names


def get_symbol_info(graph: CodeGraph, node_id: str) -> dict | None:
    """Return human-readable info about a symbol."""
    data = graph.get_node(node_id)
    if data is None:
        return None
    g = graph._g
    return {
        "id": node_id,
        "name": data.get("name", ""),
        "kind": data.get("kind", ""),
        "file_path": data.get("file_path", ""),
        "start_line": data.get("start_line"),
        "end_line": data.get("end_line"),
        "fan_in": g.in_degree(node_id),
        "fan_out": g.out_degree(node_id),
        "loc": max((data.get("end_line") or 0) - (data.get("start_line") or 0), 0),
    }
