"""Resolve raw imports to file paths and build the import map."""

import ast
import os
from pathlib import Path

from ..parsing.extractor import RawImport
from ..resolution import ResolutionContext


def build_suffix_index(file_paths: list[str]) -> dict[str, list[str]]:
    """Build a reverse suffix index: normalized suffix -> list of original paths.

    For "src/models/user.py", indexes:
      "user.py" -> ["src/models/user.py"]
      "models/user.py" -> ["src/models/user.py"]
      "src/models/user.py" -> ["src/models/user.py"]
    """
    index: dict[str, list[str]] = {}
    for fp in file_paths:
        normalized = fp.replace(os.sep, "/")
        parts = normalized.split("/")
        for i in range(len(parts)):
            suffix = "/".join(parts[i:])
            index.setdefault(suffix, []).append(fp)
    return index


def _resolve_python_imports(
    source: bytes, file_path: str, all_files: set[str], suffix_index: dict[str, list[str]]
) -> list[str]:
    """Use ast.parse to resolve Python imports to file paths."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    resolved = []
    # file_path is relative, e.g. "src/code_graph_analysis/processors/import_processor.py"
    # Convert to package parts: ["src", "code_graph_analysis", "processors", "import_processor"]
    package_parts = file_path.replace(os.sep, "/").replace("/", ".").removesuffix(".py").split(".")

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            # import foo.bar -> try to resolve foo/bar.py or foo/bar/__init__.py
            for alias in node.names:
                target = _module_to_file(alias.name.split("."), all_files, suffix_index)
                if target and target != file_path:
                    resolved.append(target)

        elif isinstance(node, ast.ImportFrom):
            level = node.level or 0
            if level > 0:
                # Relative import: go up `level` directories from current package
                if level <= len(package_parts):
                    base_parts = package_parts[:-level]
                else:
                    continue
            else:
                base_parts = []

            if node.module:
                target_parts = base_parts + node.module.split(".")
            else:
                target_parts = base_parts

            target = _module_to_file(target_parts, all_files, suffix_index)
            if target and target != file_path:
                resolved.append(target)

    return resolved


def _module_to_file(
    parts: list[str], all_files: set[str], suffix_index: dict[str, list[str]]
) -> str | None:
    """Convert module parts like ["code_graph_analysis", "models"] to a file path."""
    if not parts:
        return None

    path_str = "/".join(parts)

    # Try as a direct .py file
    candidate = path_str + ".py"
    if candidate in all_files:
        return candidate

    # Try as a package (__init__.py)
    candidate = path_str + "/__init__.py"
    if candidate in all_files:
        return candidate

    # Try suffix index for non-exact matches (handles different root prefixes)
    for attempt in [path_str + ".py", path_str + "/__init__.py"]:
        matches = suffix_index.get(attempt, [])
        if len(matches) == 1:
            return matches[0]

    return None


def resolve_import_path(
    from_file: str,
    raw_import: str,
    all_files: set[str],
    suffix_index: dict[str, list[str]],
) -> str | None:
    """Resolve a non-Python import string to a project file path.

    Tries in order:
    1. Relative path from the importing file's directory (./foo, ../foo)
    2. Suffix-based matching (handles most language import conventions)
    """
    from_dir = str(Path(from_file).parent)

    # Try relative resolution with common extensions (./foo, ../foo style)
    candidates = _resolve_relative(from_dir, raw_import, all_files)
    if candidates:
        return candidates[0]

    # Normalize import path (dots to slashes for Java-style, etc.)
    normalized = raw_import.replace(".", "/")

    # Try suffix index
    for attempt in _import_path_variants(normalized):
        matches = suffix_index.get(attempt, [])
        if len(matches) == 1:
            return matches[0]

    return None


def _resolve_relative(from_dir: str, raw_import: str, all_files: set[str]) -> list[str]:
    """Try to resolve as a relative path with various extensions."""
    extensions = ["", ".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".go", ".rs",
                  ".c", ".h", ".cpp", ".hpp", ".cs", ".rb", ".php", ".kt", ".swift",
                  "/index.ts", "/index.js", "/index.tsx", "/mod.rs", "/__init__.py"]

    base = os.path.normpath(os.path.join(from_dir, raw_import))

    results = []
    for ext in extensions:
        candidate = base + ext
        # Normalize separators
        candidate = candidate.replace(os.sep, "/")
        if candidate in all_files:
            results.append(candidate)
    return results


def _import_path_variants(normalized: str) -> list[str]:
    """Generate suffix lookup variants for an import path."""
    variants = [normalized]

    # With common extensions
    for ext in [".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".go", ".rs",
                ".c", ".h", ".cpp", ".cs", ".rb", ".php", ".kt", ".swift"]:
        variants.append(normalized + ext)

    # Index files
    for idx in ["/index.ts", "/index.js", "/index.tsx", "/mod.rs", "/__init__.py"]:
        variants.append(normalized + idx)

    return variants


def process_imports(
    file_path: str,
    raw_imports: list[RawImport],
    all_files: set[str],
    suffix_index: dict[str, list[str]],
    ctx: ResolutionContext,
    *,
    language: str = "",
    source: bytes = b"",
) -> None:
    """Resolve imports for a file and update the import map in the resolution context."""
    if language == "python" and source:
        # Use ast.parse for structured Python import resolution
        resolved_paths = _resolve_python_imports(source, file_path, all_files, suffix_index)
        for resolved in resolved_paths:
            ctx.import_map.setdefault(file_path, set()).add(resolved)
    else:
        # Use suffix-matching for all other languages
        for imp in raw_imports:
            resolved = resolve_import_path(file_path, imp.source, all_files, suffix_index)
            if resolved and resolved != file_path:
                ctx.import_map.setdefault(file_path, set()).add(resolved)
