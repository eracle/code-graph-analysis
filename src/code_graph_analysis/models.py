"""Data model for code graph nodes and relationships."""

from dataclasses import dataclass
from enum import Enum


class SymbolKind(str, Enum):
    FILE = "File"
    FUNCTION = "Function"
    CLASS = "Class"
    METHOD = "Method"
    INTERFACE = "Interface"
    STRUCT = "Struct"
    ENUM = "Enum"
    MODULE = "Module"
    CONSTRUCTOR = "Constructor"
    TRAIT = "Trait"
    IMPL = "Impl"
    NAMESPACE = "Namespace"
    MACRO = "Macro"
    TYPEDEF = "Typedef"
    UNION = "Union"
    PROPERTY = "Property"
    TEMPLATE = "Template"
    CONST = "Const"
    STATIC = "Static"
    TYPE_ALIAS = "TypeAlias"
    DELEGATE = "Delegate"
    RECORD = "Record"
    ANNOTATION = "Annotation"


class RelationKind(str, Enum):
    CALLS = "CALLS"
    IMPORTS = "IMPORTS"
    EXTENDS = "EXTENDS"
    IMPLEMENTS = "IMPLEMENTS"
    DEFINES = "DEFINES"
    HAS_METHOD = "HAS_METHOD"


@dataclass(frozen=True)
class SymbolNode:
    id: str  # "{kind}:{file_path}:{name}"
    name: str
    kind: SymbolKind
    file_path: str
    start_line: int
    end_line: int


@dataclass(frozen=True)
class Relationship:
    source_id: str
    target_id: str
    kind: RelationKind


def make_symbol_id(kind: SymbolKind, file_path: str, name: str) -> str:
    return f"{kind.value}:{file_path}:{name}"


def make_file_id(file_path: str) -> str:
    return f"{SymbolKind.FILE.value}:{file_path}"
