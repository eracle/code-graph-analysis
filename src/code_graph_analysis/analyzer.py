"""Analyzer — orchestrates parsing, symbol extraction, and graph construction."""

import os
import sys
from pathlib import Path

from .graph import CodeGraph
from .models import RelationKind, SymbolKind, SymbolNode, make_file_id, make_symbol_id
from .parsing.extractor import FileExtractions, extract_file
from .parsing.languages import EXTENSION_MAP, language_from_extension
from .parsing.parser import get_query, is_language_available, parse_file
from .processors.call_processor import process_calls
from .processors.heritage_processor import process_heritage
from .processors.import_processor import build_suffix_index, process_imports
from .resolution import ResolutionContext
from .symbol_table import SymbolTable


def _should_skip(path: str) -> bool:
    """Skip common non-source directories and files."""
    parts = path.replace(os.sep, "/").split("/")
    skip_dirs = {
        "node_modules", ".git", "__pycache__", ".venv", "venv",
        "dist", "build", ".tox", ".mypy_cache", ".pytest_cache",
        "vendor", "target", ".next", ".nuxt", "coverage",
    }
    return any(p in skip_dirs for p in parts)


def _collect_files(root: Path) -> list[Path]:
    """Walk the directory and collect source files."""
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        # Prune skipped directories in-place
        dirnames[:] = [d for d in dirnames if not _should_skip(d)]
        for fname in filenames:
            ext = os.path.splitext(fname)[1]
            if ext in EXTENSION_MAP:
                full = Path(dirpath) / fname
                rel = full.relative_to(root)
                if not _should_skip(str(rel)):
                    files.append(full)
    return files


def _pass1_extract(
    files: list[Path],
    rel_paths: list[str],
    root: Path,
    graph: CodeGraph,
    symbols: SymbolTable,
    ctx: ResolutionContext,
    suffix_index: dict,
    all_files_set: set[str],
    verbose: bool,
) -> list[tuple[str, FileExtractions]]:
    """Pass 1: Parse all files, extract symbols & imports."""
    file_extractions: list[tuple[str, FileExtractions]] = []

    for file_path, rel_path in zip(files, rel_paths):
        ext = file_path.suffix
        lang_name = language_from_extension(ext)
        if lang_name is None:
            continue
        if not is_language_available(lang_name):
            if verbose:
                print(f"  Skipping {rel_path} (no {lang_name} parser)", file=sys.stderr)
            continue

        query_str = get_query(lang_name)
        if query_str is None:
            continue

        try:
            source = file_path.read_bytes()
        except OSError:
            continue

        result = parse_file(source, lang_name)
        if result is None:
            continue
        tree, lang = result

        try:
            extractions = extract_file(tree, lang, query_str)
        except Exception as e:
            if verbose:
                print(f"  Query error for {rel_path}: {e}", file=sys.stderr)
            continue

        # Add file node
        file_id = make_file_id(rel_path)
        graph.add_symbol(SymbolNode(
            id=file_id, name=file_path.name, kind=SymbolKind.FILE,
            file_path=rel_path, start_line=1, end_line=0,
        ))

        # Register symbols
        for sym in extractions.symbols:
            node_id = make_symbol_id(sym.kind, rel_path, sym.name)
            node = SymbolNode(
                id=node_id, name=sym.name, kind=sym.kind,
                file_path=rel_path, start_line=sym.start_line, end_line=sym.end_line,
            )
            graph.add_symbol(node)
            symbols.add(rel_path, sym.name, node_id, sym.kind)

            # File DEFINES symbol
            graph.add_relationship(file_id, node_id, RelationKind.DEFINES)

        # Process imports (updates ctx.import_map)
        process_imports(
            rel_path, extractions.imports, all_files_set, suffix_index, ctx,
            language=lang_name, source=source,
        )

        file_extractions.append((rel_path, extractions))

    return file_extractions


def _pass2_resolve(
    file_extractions: list[tuple[str, FileExtractions]],
    ctx: ResolutionContext,
    graph: CodeGraph,
) -> None:
    """Pass 2: Resolve calls & heritage (needs complete symbol table + import map)."""
    for rel_path, extractions in file_extractions:
        process_calls(rel_path, extractions.calls, extractions.symbols, ctx, graph)
        process_heritage(rel_path, extractions.heritage, ctx, graph)


def analyze(root: Path, verbose: bool = False) -> CodeGraph:
    """Analyze a codebase and return the constructed code graph."""
    root = root.resolve()
    files = _collect_files(root)

    if verbose:
        print(f"Found {len(files)} source files", file=sys.stderr)

    graph = CodeGraph()
    symbols = SymbolTable()
    ctx = ResolutionContext(symbols)

    # Relative paths for all files
    rel_paths = [str(f.relative_to(root)) for f in files]
    all_files_set = set(rel_paths)
    suffix_index = build_suffix_index(rel_paths)

    # ---- Pass 1: Parse all files, extract symbols & imports ----
    file_extractions = _pass1_extract(
        files, rel_paths, root, graph, symbols, ctx, suffix_index, all_files_set, verbose,
    )

    if verbose:
        print(
            f"Symbols: {symbols.global_symbol_count} unique names across {symbols.file_count} files",
            file=sys.stderr,
        )
        import_edges = sum(len(v) for v in ctx.import_map.values())
        print(f"Import edges: {import_edges}", file=sys.stderr)

    # ---- Pass 2: Resolve calls & heritage (needs complete symbol table + import map) ----
    _pass2_resolve(file_extractions, ctx, graph)

    if verbose:
        stats = graph.stats()
        print(
            f"Graph: {stats['nodes']} nodes, {stats['edges']} edges",
            file=sys.stderr,
        )
        for kind, count in sorted(stats["by_kind"].items()):
            print(f"  {kind}: {count}", file=sys.stderr)
        for kind, count in sorted(stats["edge_kinds"].items()):
            print(f"  {kind}: {count}", file=sys.stderr)

    return graph
