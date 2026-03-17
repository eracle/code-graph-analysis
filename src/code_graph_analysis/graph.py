"""NetworkX graph wrapper with pickle persistence."""

import pickle
from pathlib import Path

import networkx as nx

from .models import RelationKind, SymbolNode


DEFAULT_STORAGE_DIR = ".code-graph"
DEFAULT_GRAPH_FILE = "graph.pickle"


class CodeGraph:
    """Directed graph of code symbols and their relationships."""

    def __init__(self) -> None:
        self._g = nx.DiGraph()

    def add_symbol(self, symbol: SymbolNode) -> None:
        self._g.add_node(
            symbol.id,
            name=symbol.name,
            kind=symbol.kind.value,
            file_path=symbol.file_path,
            start_line=symbol.start_line,
            end_line=symbol.end_line,
        )

    def add_relationship(self, source_id: str, target_id: str, kind: RelationKind) -> None:
        if source_id not in self._g:
            return
        if target_id not in self._g:
            return
        self._g.add_edge(source_id, target_id, kind=kind.value)

    def get_node(self, node_id: str) -> dict | None:
        if node_id in self._g:
            return dict(self._g.nodes[node_id])
        return None

    def predecessors(self, node_id: str) -> list[tuple[str, dict]]:
        """Return (neighbor_id, edge_data) for all incoming edges."""
        result = []
        for pred in self._g.predecessors(node_id):
            edge_data = self._g.edges[pred, node_id]
            result.append((pred, dict(edge_data)))
        return result

    def successors(self, node_id: str) -> list[tuple[str, dict]]:
        """Return (neighbor_id, edge_data) for all outgoing edges."""
        result = []
        for succ in self._g.successors(node_id):
            edge_data = self._g.edges[node_id, succ]
            result.append((succ, dict(edge_data)))
        return result

    def find_by_name(self, name: str) -> list[str]:
        """Find all node IDs matching the given symbol name."""
        return [nid for nid, data in self._g.nodes(data=True) if data.get("name") == name]

    def search_by_name(self, pattern: str, limit: int = 50) -> list[tuple[str, dict]]:
        """Case-insensitive substring search over node names."""
        p = pattern.lower()
        results = []
        for nid, data in self._g.nodes(data=True):
            if p in data.get("name", "").lower():
                results.append((nid, dict(data)))
                if len(results) >= limit:
                    break
        return results

    def in_degree(self, node_id: str) -> int:
        return self._g.in_degree(node_id)

    def out_degree(self, node_id: str) -> int:
        return self._g.out_degree(node_id)

    def pagerank(self) -> dict[str, float]:
        return nx.pagerank(self._g)

    def betweenness_centrality(self) -> dict[str, float]:
        return nx.betweenness_centrality(self._g)

    def clustering(self) -> dict[str, float]:
        return nx.clustering(self._g.to_undirected())

    def nodes_data(self) -> list[tuple[str, dict]]:
        return [(nid, dict(data)) for nid, data in self._g.nodes(data=True)]

    @property
    def node_count(self) -> int:
        return self._g.number_of_nodes()

    @property
    def edge_count(self) -> int:
        return self._g.number_of_edges()

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump(self._g, f, protocol=pickle.HIGHEST_PROTOCOL)

    @classmethod
    def load(cls, path: Path) -> "CodeGraph":
        with open(path, "rb") as f:
            g = pickle.load(f)
        cg = cls()
        cg._g = g
        return cg

    def stats(self) -> dict:
        kinds: dict[str, int] = {}
        for _, data in self._g.nodes(data=True):
            k = data.get("kind", "Unknown")
            kinds[k] = kinds.get(k, 0) + 1
        edge_kinds: dict[str, int] = {}
        for _, _, data in self._g.edges(data=True):
            k = data.get("kind", "Unknown")
            edge_kinds[k] = edge_kinds.get(k, 0) + 1
        return {"nodes": self.node_count, "edges": self.edge_count, "by_kind": kinds, "edge_kinds": edge_kinds}
