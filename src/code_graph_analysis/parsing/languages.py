"""File extension to tree-sitter language mapping."""

EXTENSION_MAP: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "javascript",
    ".java": "java",
    ".go": "go",
    ".rs": "rust",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".hh": "cpp",
    ".cs": "c_sharp",
    ".rb": "ruby",
    ".php": "php",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".swift": "swift",
}

# Names that should never produce a CALLS edge
BUILTINS = frozenset({
    # Python
    "print", "len", "range", "str", "int", "float", "list", "dict", "set",
    "tuple", "bool", "type", "isinstance", "issubclass", "super", "property",
    "staticmethod", "classmethod", "enumerate", "zip", "map", "filter",
    "sorted", "reversed", "any", "all", "min", "max", "sum", "abs",
    "hasattr", "getattr", "setattr", "delattr", "open", "input",
    # JS/TS
    "console", "require", "setTimeout", "setInterval", "clearTimeout",
    "clearInterval", "parseInt", "parseFloat", "isNaN", "isFinite",
    "JSON", "Math", "Object", "Array", "String", "Number", "Boolean",
    "Promise", "Error", "RegExp", "Date", "Map", "Set", "WeakMap", "WeakSet",
    "Symbol", "Proxy", "Reflect",
    # Go
    "make", "append", "copy", "delete", "len", "cap", "new", "panic",
    "recover", "close", "print", "println",
    # Rust
    "println", "eprintln", "format", "vec", "todo", "unimplemented",
    "unreachable", "assert", "assert_eq", "assert_ne", "dbg",
    # Java/C#
    "System", "Console", "Math",
    # General
    "log", "warn", "error", "debug", "info", "trace",
})


def language_from_extension(ext: str) -> str | None:
    return EXTENSION_MAP.get(ext)


def is_builtin(name: str) -> bool:
    return name in BUILTINS
