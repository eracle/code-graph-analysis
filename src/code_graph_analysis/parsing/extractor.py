"""Extract symbols, calls, imports, and heritage from a parsed AST."""

from dataclasses import dataclass

import tree_sitter

from ..models import SymbolKind


# Map query capture definition suffixes to SymbolKind
_DEFINITION_MAP: dict[str, SymbolKind] = {
    "definition.function": SymbolKind.FUNCTION,
    "definition.class": SymbolKind.CLASS,
    "definition.method": SymbolKind.METHOD,
    "definition.interface": SymbolKind.INTERFACE,
    "definition.struct": SymbolKind.STRUCT,
    "definition.enum": SymbolKind.ENUM,
    "definition.module": SymbolKind.MODULE,
    "definition.constructor": SymbolKind.CONSTRUCTOR,
    "definition.trait": SymbolKind.TRAIT,
    "definition.impl": SymbolKind.IMPL,
    "definition.namespace": SymbolKind.NAMESPACE,
    "definition.macro": SymbolKind.MACRO,
    "definition.typedef": SymbolKind.TYPEDEF,
    "definition.union": SymbolKind.UNION,
    "definition.property": SymbolKind.PROPERTY,
    "definition.template": SymbolKind.TEMPLATE,
    "definition.const": SymbolKind.CONST,
    "definition.static": SymbolKind.STATIC,
    "definition.type": SymbolKind.TYPE_ALIAS,
    "definition.delegate": SymbolKind.DELEGATE,
    "definition.record": SymbolKind.RECORD,
    "definition.annotation": SymbolKind.ANNOTATION,
}


@dataclass
class RawSymbol:
    name: str
    kind: SymbolKind
    start_line: int
    end_line: int


@dataclass
class RawCall:
    caller_node: tree_sitter.Node  # the enclosing @call node, for finding parent scope
    name: str


@dataclass
class RawImport:
    source: str


@dataclass
class RawHeritage:
    class_name: str
    parent_name: str
    kind: str  # "extends" or "implements"


@dataclass
class FileExtractions:
    symbols: list[RawSymbol]
    calls: list[RawCall]
    imports: list[RawImport]
    heritage: list[RawHeritage]


def extract_file(
    tree: tree_sitter.Tree,
    lang: tree_sitter.Language,
    query_str: str,
) -> FileExtractions:
    """Run a tree-sitter query and extract all code elements."""
    symbols: list[RawSymbol] = []
    calls: list[RawCall] = []
    imports: list[RawImport] = []
    heritage: list[RawHeritage] = []

    query = tree_sitter.Query(lang, query_str)
    cursor = tree_sitter.QueryCursor(query)

    for _, captures_dict in cursor.matches(tree.root_node):
        # captures_dict: {capture_name: [node, ...]}
        capture_names = set(captures_dict.keys())

        # --- Definitions ---
        for def_suffix, kind in _DEFINITION_MAP.items():
            if def_suffix in capture_names and "name" in capture_names:
                name_nodes = captures_dict["name"]
                def_nodes = captures_dict[def_suffix]
                if name_nodes and def_nodes:
                    name_text = name_nodes[0].text.decode("utf-8", errors="replace")
                    def_node = def_nodes[0]
                    symbols.append(RawSymbol(
                        name=name_text,
                        kind=kind,
                        start_line=def_node.start_point.row + 1,
                        end_line=def_node.end_point.row + 1,
                    ))
                break  # only one definition type per match

        # --- Imports ---
        if "import" in capture_names and "import.source" in capture_names:
            source_nodes = captures_dict["import.source"]
            if source_nodes:
                raw = source_nodes[0].text.decode("utf-8", errors="replace")
                # Strip quotes
                raw = raw.strip("'\"<>")
                if raw:
                    imports.append(RawImport(source=raw))

        # --- Calls ---
        if "call" in capture_names and "call.name" in capture_names:
            name_nodes = captures_dict["call.name"]
            call_nodes = captures_dict["call"]
            if name_nodes and call_nodes:
                name_text = name_nodes[0].text.decode("utf-8", errors="replace")
                calls.append(RawCall(caller_node=call_nodes[0], name=name_text))

        # --- Heritage ---
        if "heritage" in capture_names or "heritage.impl" in capture_names:
            class_nodes = captures_dict.get("heritage.class", [])
            extends_nodes = captures_dict.get("heritage.extends", [])
            impl_nodes = captures_dict.get("heritage.implements", [])
            trait_nodes = captures_dict.get("heritage.trait", [])

            if class_nodes:
                class_name = class_nodes[0].text.decode("utf-8", errors="replace")
                for ext_node in extends_nodes:
                    heritage.append(RawHeritage(
                        class_name=class_name,
                        parent_name=ext_node.text.decode("utf-8", errors="replace"),
                        kind="extends",
                    ))
                for impl_node in impl_nodes:
                    heritage.append(RawHeritage(
                        class_name=class_name,
                        parent_name=impl_node.text.decode("utf-8", errors="replace"),
                        kind="implements",
                    ))
                for trait_node in trait_nodes:
                    heritage.append(RawHeritage(
                        class_name=class_name,
                        parent_name=trait_node.text.decode("utf-8", errors="replace"),
                        kind="implements",
                    ))

    return FileExtractions(symbols=symbols, calls=calls, imports=imports, heritage=heritage)
