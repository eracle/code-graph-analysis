"""Tiered name resolution: same-file -> import-scoped -> global (unambiguous only)."""

from .symbol_table import SymbolDefinition, SymbolTable


class ResolutionContext:
    """Resolves a name from a file to a SymbolDefinition using tiered lookup."""

    def __init__(self, symbols: SymbolTable) -> None:
        self.symbols = symbols
        # file_path -> set of file_paths it imports from
        self.import_map: dict[str, set[str]] = {}

    def resolve(self, name: str, from_file: str) -> SymbolDefinition | None:
        # Tier 1: same file
        local = self.symbols.lookup_exact(from_file, name)
        if local is not None:
            return local

        all_defs = self.symbols.lookup_global(name)
        if not all_defs:
            return None

        # Tier 2: import-scoped — only definitions in files imported by from_file
        imported_files = self.import_map.get(from_file)
        if imported_files:
            import_defs = [d for d in all_defs if d.file_path in imported_files]
            if len(import_defs) == 1:
                return import_defs[0]

        # Tier 3: global — accept only if unambiguous
        if len(all_defs) == 1:
            return all_defs[0]

        return None
