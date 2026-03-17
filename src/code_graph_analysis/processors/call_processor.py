"""Resolve raw calls to graph edges using tiered resolution."""

from ..graph import CodeGraph
from ..models import RelationKind, SymbolKind, make_file_id, make_symbol_id
from ..parsing.extractor import RawCall, RawSymbol
from ..parsing.languages import is_builtin
from ..resolution import ResolutionContext

# Symbol kinds that represent callable targets
CALLABLE_KINDS = frozenset({
    SymbolKind.FUNCTION,
    SymbolKind.METHOD,
    SymbolKind.CONSTRUCTOR,
    SymbolKind.MACRO,
})

# Kinds that can be targets for constructor-style calls (new Foo())
CONSTRUCTOR_TARGET_KINDS = frozenset({
    SymbolKind.CONSTRUCTOR,
    SymbolKind.CLASS,
    SymbolKind.STRUCT,
    SymbolKind.RECORD,
})

# Node types that indicate a function/method scope in tree-sitter
_FUNCTION_NODE_TYPES = frozenset({
    "function_definition", "function_declaration", "method_definition",
    "method_declaration", "function_item", "arrow_function",
    "function_expression", "lambda", "function",
})


def _find_enclosing_function(
    node: object,
    file_path: str,
    file_symbols: list[RawSymbol],
) -> str | None:
    """Walk up the AST to find the enclosing function/method scope.

    Returns a symbol ID if found, else None (meaning file-level scope).
    """
    current = getattr(node, "parent", None)
    while current is not None:
        if current.type in _FUNCTION_NODE_TYPES:
            # Find the name child
            name_node = current.child_by_field_name("name")
            if name_node:
                func_name = name_node.text.decode("utf-8", errors="replace")
                # Find matching symbol to get its ID
                for sym in file_symbols:
                    if sym.name == func_name:
                        return make_symbol_id(sym.kind, file_path, sym.name)
                # Fallback: construct an ID
                return make_symbol_id(SymbolKind.FUNCTION, file_path, func_name)
        current = current.parent
    return None


def process_calls(
    file_path: str,
    raw_calls: list[RawCall],
    file_symbols: list[RawSymbol],
    ctx: ResolutionContext,
    graph: CodeGraph,
) -> None:
    """Resolve calls and add CALLS edges to the graph."""
    for call in raw_calls:
        if is_builtin(call.name):
            continue

        resolved = ctx.resolve(call.name, file_path)
        if resolved is None:
            continue

        # Filter to callable kinds
        if resolved.kind not in CALLABLE_KINDS and resolved.kind not in CONSTRUCTOR_TARGET_KINDS:
            continue

        # Find the enclosing function (caller)
        source_id = _find_enclosing_function(call.caller_node, file_path, file_symbols)
        if source_id is None:
            source_id = make_file_id(file_path)

        target_id = resolved.node_id
        graph.add_relationship(source_id, target_id, RelationKind.CALLS)
