"""Tree-sitter parser manager — loads languages lazily and parses files."""

from importlib import import_module

import tree_sitter

from .queries import LANGUAGE_QUERIES


# Maps language name to the Python module that provides it
_LANGUAGE_MODULES: dict[str, str] = {
    "python": "tree_sitter_python",
    "typescript": "tree_sitter_typescript",
    "tsx": "tree_sitter_typescript",
    "javascript": "tree_sitter_javascript",
    "java": "tree_sitter_java",
    "go": "tree_sitter_go",
    "rust": "tree_sitter_rust",
    "c": "tree_sitter_c",
    "cpp": "tree_sitter_cpp",
    "c_sharp": "tree_sitter_c_sharp",
    "ruby": "tree_sitter_ruby",
    "php": "tree_sitter_php",
    "kotlin": "tree_sitter_kotlin",
    "swift": "tree_sitter_swift",
}

# Language function name overrides (some packages export typescript/tsx variants)
_LANGUAGE_FUNC: dict[str, str] = {
    "tsx": "language_tsx",
    "typescript": "language_typescript",
}

# Cache for loaded Language objects
_languages: dict[str, tree_sitter.Language] = {}
_available: dict[str, bool] = {}


def _load_language(lang_name: str) -> tree_sitter.Language | None:
    if lang_name in _languages:
        return _languages[lang_name]

    if lang_name in _available and not _available[lang_name]:
        return None

    module_name = _LANGUAGE_MODULES.get(lang_name)
    if not module_name:
        _available[lang_name] = False
        return None

    try:
        mod = import_module(module_name)
        func_name = _LANGUAGE_FUNC.get(lang_name, "language")
        lang_func = getattr(mod, func_name)
        capsule = lang_func()
        lang = tree_sitter.Language(capsule)
        _languages[lang_name] = lang
        _available[lang_name] = True
        return lang
    except (ImportError, AttributeError):
        _available[lang_name] = False
        return None


def is_language_available(lang_name: str) -> bool:
    if lang_name in _available:
        return _available[lang_name]
    return _load_language(lang_name) is not None


def parse_file(source: bytes, lang_name: str) -> tuple[tree_sitter.Tree, tree_sitter.Language] | None:
    """Parse source bytes with the given language. Returns (tree, language) or None."""
    lang = _load_language(lang_name)
    if lang is None:
        return None

    parser = tree_sitter.Parser(lang)
    tree = parser.parse(source)
    return tree, lang


def get_query(lang_name: str) -> str | None:
    return LANGUAGE_QUERIES.get(lang_name)
