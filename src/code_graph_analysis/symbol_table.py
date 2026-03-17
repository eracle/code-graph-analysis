"""Dual-index symbol table for fast lookup during resolution."""

from dataclasses import dataclass

from .models import SymbolKind


@dataclass
class SymbolDefinition:
    node_id: str
    file_path: str
    kind: SymbolKind
    owner_id: str | None = None


class SymbolTable:
    """Two indexes: file-local (exact) and global (by name)."""

    def __init__(self) -> None:
        # file_path -> {name -> SymbolDefinition}
        self._file_index: dict[str, dict[str, SymbolDefinition]] = {}
        # name -> [SymbolDefinition, ...]
        self._global_index: dict[str, list[SymbolDefinition]] = {}

    def add(
        self,
        file_path: str,
        name: str,
        node_id: str,
        kind: SymbolKind,
        owner_id: str | None = None,
    ) -> None:
        defn = SymbolDefinition(node_id=node_id, file_path=file_path, kind=kind, owner_id=owner_id)
        self._file_index.setdefault(file_path, {})[name] = defn
        self._global_index.setdefault(name, []).append(defn)

    def lookup_exact(self, file_path: str, name: str) -> SymbolDefinition | None:
        """Tier 1: look up a symbol defined in a specific file."""
        return self._file_index.get(file_path, {}).get(name)

    def lookup_global(self, name: str) -> list[SymbolDefinition]:
        """All definitions of this name across the project."""
        return self._global_index.get(name, [])

    @property
    def file_count(self) -> int:
        return len(self._file_index)

    @property
    def global_symbol_count(self) -> int:
        return len(self._global_index)
