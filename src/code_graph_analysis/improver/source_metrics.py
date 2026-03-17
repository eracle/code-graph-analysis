"""Tier 2 source-level metrics extracted via regex/indentation (no full AST)."""

from __future__ import annotations

import re
from pathlib import Path

from ..parsing.languages import EXTENSION_MAP

# Language families for metric extraction
_PYTHON_LANGS = {"python"}
_BRACE_LANGS = {
    "typescript", "tsx", "javascript", "java", "go", "rust",
    "c", "cpp", "c_sharp", "kotlin", "swift", "php", "ruby",
}

# Branch keywords per family
_PY_BRANCH_RE = re.compile(
    r"\b(if|elif|for|while|except)\b|(?<!\w)(and|or)(?!\w)"
)
_BRACE_BRANCH_RE = re.compile(
    r"\b(if|for|while|switch|case|catch)\b|\&\&|\|\|"
)

# Function signature patterns
_PY_FUNC_SIG = re.compile(r"^\s*def\s+\w+\s*\(([^)]*)\)", re.MULTILINE)
_BRACE_FUNC_SIG = re.compile(r"\w+\s*\(([^)]*)\)\s*[{:]", re.MULTILINE)

# Assignment patterns
_PY_ASSIGN = re.compile(r"^\s+\w+\s*=[^=]", re.MULTILINE)
_JS_VAR = re.compile(r"\b(let|const|var)\s+", re.MULTILINE)

_EMPTY_METRICS = {
    "cyclomatic_complexity": 0,
    "parameter_count": 0,
    "nesting_depth": 0,
    "return_count": 0,
    "has_try_catch": 0.0,
    "local_variable_count": 0,
}


def _detect_language(file_path: str) -> str | None:
    ext = Path(file_path).suffix.lower()
    return EXTENSION_MAP.get(ext)


def _extract_for_python(source: str) -> dict:
    complexity = len(_PY_BRANCH_RE.findall(source)) + 1
    params = 0
    m = _PY_FUNC_SIG.search(source)
    if m:
        raw = [p.strip() for p in m.group(1).split(",") if p.strip()]
        params = len([p for p in raw if p not in ("self", "cls")])

    # Nesting: max indentation relative to function base
    lines = source.splitlines()
    base_indent = None
    max_extra = 0
    for line in lines:
        stripped = line.lstrip()
        if not stripped:
            continue
        indent = len(line) - len(stripped)
        if base_indent is None:
            base_indent = indent
        else:
            extra = max(indent - base_indent, 0)
            # Convert spaces to levels (assume 4-space indent)
            max_extra = max(max_extra, extra // 4)

    return_count = len(re.findall(r"\breturn\b", source))
    has_try = 1.0 if re.search(r"\b(try|except|finally)\b", source) else 0.0
    local_vars = len(_PY_ASSIGN.findall(source))

    return {
        "cyclomatic_complexity": complexity,
        "parameter_count": params,
        "nesting_depth": max_extra,
        "return_count": return_count,
        "has_try_catch": has_try,
        "local_variable_count": local_vars,
    }


def _extract_for_brace(source: str, lang: str) -> dict:
    complexity = len(_BRACE_BRANCH_RE.findall(source)) + 1
    params = 0
    m = _BRACE_FUNC_SIG.search(source)
    if m:
        raw = [p.strip() for p in m.group(1).split(",") if p.strip()]
        params = len(raw)

    # Nesting: max brace depth
    max_depth = 0
    depth = 0
    for ch in source:
        if ch == "{":
            depth += 1
            max_depth = max(max_depth, depth)
        elif ch == "}":
            depth = max(depth - 1, 0)

    return_count = len(re.findall(r"\breturn\b", source))
    has_try = 1.0 if re.search(r"\b(try|catch|finally)\b", source) else 0.0

    if lang in ("typescript", "tsx", "javascript"):
        local_vars = len(_JS_VAR.findall(source))
    else:
        local_vars = 0

    return {
        "cyclomatic_complexity": complexity,
        "parameter_count": params,
        "nesting_depth": max_depth,
        "return_count": return_count,
        "has_try_catch": has_try,
        "local_variable_count": local_vars,
    }


def extract_all_source_metrics(
    nodes: list[tuple[str, dict]],
    repo_root: Path | None = None,
) -> dict[str, dict]:
    """Extract source-level metrics for each node.

    Args:
        nodes: List of (node_id, node_data) tuples with file_path/start_line/end_line.
        repo_root: Repository root for resolving file paths.

    Returns:
        Mapping of node_id to metrics dict.
    """
    root = repo_root or Path.cwd()
    file_cache: dict[str, list[str] | None] = {}
    result: dict[str, dict] = {}

    for nid, data in nodes:
        file_path = data.get("file_path", "")
        start = data.get("start_line")
        end = data.get("end_line")

        if not file_path or start is None or end is None:
            result[nid] = dict(_EMPTY_METRICS)
            continue

        lang = _detect_language(file_path)
        if lang is None:
            result[nid] = dict(_EMPTY_METRICS)
            continue

        # Cache file reads
        if file_path not in file_cache:
            full = root / file_path
            try:
                file_cache[file_path] = full.read_text(errors="replace").splitlines()
            except OSError:
                file_cache[file_path] = None

        lines = file_cache[file_path]
        if lines is None:
            result[nid] = dict(_EMPTY_METRICS)
            continue

        # Extract source range (1-indexed)
        source = "\n".join(lines[max(start - 1, 0):end])
        if not source.strip():
            result[nid] = dict(_EMPTY_METRICS)
            continue

        if lang in _PYTHON_LANGS:
            result[nid] = _extract_for_python(source)
        elif lang in _BRACE_LANGS:
            result[nid] = _extract_for_brace(source, lang)
        else:
            result[nid] = dict(_EMPTY_METRICS)

    return result


SOURCE_METRIC_NAMES = list(_EMPTY_METRICS.keys())
