"""Extract Tier 1 feature vectors from a CodeGraph."""

from __future__ import annotations

import re

import numpy as np
import networkx as nx

from ..graph import CodeGraph
from ..models import SymbolKind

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
) -> tuple[np.ndarray, list[str], list[str]]:
    """Build a feature matrix from graph metrics (Tier 1).

    Args:
        graph: The code graph to extract features from.
        exclude_patterns: Regex patterns to exclude file paths. Uses sensible
            defaults (vendored libs, minified files) if None. Pass [] to
            include everything.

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

    # Build feature rows
    numeric_names = [
        "fan_in", "fan_out", "fan_ratio", "is_leaf", "is_root",
        "loc", "pagerank", "betweenness", "clustering_coeff",
    ]
    feature_names = numeric_names + [f"kind_{k}" for k in _KIND_ORDER]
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

        kind_onehot = [0.0] * n_kind
        kind_val = data.get("kind", "")
        if kind_val in _KIND_INDEX:
            kind_onehot[_KIND_INDEX[kind_val]] = 1.0

        rows.append(numeric + kind_onehot)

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
