"""Integration tests for the analyzer and processors."""

import textwrap
from pathlib import Path

from code_graph_analysis.analyzer import analyze
from code_graph_analysis.graph import CodeGraph
from code_graph_analysis.models import RelationKind, SymbolKind, SymbolNode, make_file_id, make_symbol_id
from code_graph_analysis.processors.call_processor import process_calls
from code_graph_analysis.processors.heritage_processor import process_heritage
from code_graph_analysis.processors.import_processor import (
    build_suffix_index,
    process_imports,
    resolve_import_path,
    _module_to_file,
)
from code_graph_analysis.parsing.extractor import RawCall, RawHeritage, RawImport, RawSymbol
from code_graph_analysis.resolution import ResolutionContext
from code_graph_analysis.symbol_table import SymbolTable


# --- Analyzer integration ---


class TestAnalyzeIntegration:
    def _make_repo(self, tmp_path: Path) -> Path:
        """Create a minimal Python project for analysis."""
        src = tmp_path / "src"
        src.mkdir()
        (src / "__init__.py").write_text("")
        (src / "models.py").write_text(textwrap.dedent("""\
            class User:
                def __init__(self, name):
                    self.name = name

                def greet(self):
                    return f"Hello, {self.name}"
        """))
        (src / "service.py").write_text(textwrap.dedent("""\
            from .models import User

            def create_user(name):
                return User(name)

            def welcome(name):
                user = create_user(name)
                return user.greet()
        """))
        return tmp_path

    def test_analyze_finds_symbols(self, tmp_path):
        repo = self._make_repo(tmp_path)
        graph = analyze(repo)
        assert graph.node_count > 0
        assert graph.edge_count > 0

    def test_analyze_finds_classes_and_functions(self, tmp_path):
        repo = self._make_repo(tmp_path)
        graph = analyze(repo)
        # Should find the User class
        user_ids = graph.find_by_name("User")
        assert len(user_ids) >= 1
        user_data = graph.get_node(user_ids[0])
        assert user_data["kind"] == SymbolKind.CLASS.value

        # Should find create_user function
        cu_ids = graph.find_by_name("create_user")
        assert len(cu_ids) >= 1

    def test_analyze_creates_calls_edges(self, tmp_path):
        repo = self._make_repo(tmp_path)
        graph = analyze(repo)
        # welcome calls create_user
        welcome_ids = graph.find_by_name("welcome")
        if welcome_ids:
            callees = graph.successors(welcome_ids[0])
            callee_names = [
                graph.get_node(nid)["name"]
                for nid, _ in callees
                if graph.get_node(nid)
            ]
            assert "create_user" in callee_names

    def test_analyze_creates_defines_edges(self, tmp_path):
        repo = self._make_repo(tmp_path)
        graph = analyze(repo)
        # File should DEFINE the symbols in it
        user_ids = graph.find_by_name("User")
        if user_ids:
            preds = graph.predecessors(user_ids[0])
            has_defines = any(
                ed.get("kind") == RelationKind.DEFINES.value
                for _, ed in preds
            )
            assert has_defines

    def test_analyze_stats(self, tmp_path):
        repo = self._make_repo(tmp_path)
        graph = analyze(repo)
        stats = graph.stats()
        assert stats["nodes"] > 0
        assert stats["edges"] > 0
        assert "File" in stats["by_kind"]
        assert "DEFINES" in stats["edge_kinds"]

    def test_analyze_skips_venv(self, tmp_path):
        repo = self._make_repo(tmp_path)
        venv = tmp_path / ".venv" / "lib.py"
        venv.parent.mkdir(parents=True)
        venv.write_text("def vendored(): pass\n")
        graph = analyze(repo)
        assert graph.find_by_name("vendored") == []

    def test_analyze_empty_dir(self, tmp_path):
        graph = analyze(tmp_path)
        assert graph.node_count == 0
        assert graph.edge_count == 0


# --- Import processor ---


class TestBuildSuffixIndex:
    def test_basic_indexing(self):
        paths = ["src/models/user.py", "src/utils.py"]
        idx = build_suffix_index(paths)
        assert "user.py" in idx
        assert "src/models/user.py" in idx.get("user.py", [])
        assert idx["user.py"] == ["src/models/user.py"]
        assert idx["models/user.py"] == ["src/models/user.py"]

    def test_ambiguous_suffix(self):
        paths = ["a/utils.py", "b/utils.py"]
        idx = build_suffix_index(paths)
        assert len(idx["utils.py"]) == 2


class TestModuleToFile:
    def test_direct_py(self):
        all_files = {"src/models.py", "src/utils.py"}
        idx = build_suffix_index(list(all_files))
        assert _module_to_file(["src", "models"], all_files, idx) == "src/models.py"

    def test_package_init(self):
        all_files = {"src/models/__init__.py"}
        idx = build_suffix_index(list(all_files))
        assert _module_to_file(["src", "models"], all_files, idx) == "src/models/__init__.py"

    def test_suffix_fallback(self):
        all_files = {"project/src/models.py"}
        idx = build_suffix_index(list(all_files))
        # "src/models" won't match directly but suffix should
        result = _module_to_file(["src", "models"], all_files, idx)
        assert result == "project/src/models.py"

    def test_not_found(self):
        all_files = {"src/other.py"}
        idx = build_suffix_index(list(all_files))
        assert _module_to_file(["nonexistent"], all_files, idx) is None

    def test_empty_parts(self):
        assert _module_to_file([], set(), {}) is None


class TestResolveImportPath:
    def test_relative_import(self):
        all_files = {"src/models.py", "src/service.py"}
        idx = build_suffix_index(list(all_files))
        result = resolve_import_path("src/service.py", "./models", all_files, idx)
        assert result == "src/models.py"

    def test_suffix_import(self):
        all_files = {"lib/src/models.py"}
        idx = build_suffix_index(list(all_files))
        result = resolve_import_path("app.py", "src.models", all_files, idx)
        assert result == "lib/src/models.py"

    def test_not_found(self):
        all_files = {"src/other.py"}
        idx = build_suffix_index(list(all_files))
        result = resolve_import_path("app.py", "nonexistent", all_files, idx)
        assert result is None


class TestProcessImports:
    def test_python_imports(self, tmp_path):
        source = b"from .models import User\n"
        all_files = {"src/__init__.py", "src/models.py", "src/service.py"}
        idx = build_suffix_index(list(all_files))
        st = SymbolTable()
        ctx = ResolutionContext(st)

        process_imports(
            "src/service.py", [], all_files, idx, ctx,
            language="python", source=source,
        )
        assert "src/models.py" in ctx.import_map.get("src/service.py", set())

    def test_non_python_imports(self):
        all_files = {"src/models.ts", "src/service.ts"}
        idx = build_suffix_index(list(all_files))
        st = SymbolTable()
        ctx = ResolutionContext(st)
        raw_imports = [RawImport(source="./models")]

        process_imports(
            "src/service.ts", raw_imports, all_files, idx, ctx,
            language="typescript",
        )
        assert "src/models.ts" in ctx.import_map.get("src/service.ts", set())


# --- Heritage processor ---


class TestProcessHeritage:
    def test_extends(self):
        graph = CodeGraph()
        st = SymbolTable()
        ctx = ResolutionContext(st)

        graph.add_symbol(SymbolNode(
            "Class:a.py:Base", "Base", SymbolKind.CLASS, "a.py", 1, 5,
        ))
        graph.add_symbol(SymbolNode(
            "Class:a.py:Child", "Child", SymbolKind.CLASS, "a.py", 7, 12,
        ))
        st.add("a.py", "Base", "Class:a.py:Base", SymbolKind.CLASS)
        st.add("a.py", "Child", "Class:a.py:Child", SymbolKind.CLASS)

        heritage = [RawHeritage(class_name="Child", parent_name="Base", kind="extends")]
        process_heritage("a.py", heritage, ctx, graph)

        succs = graph.successors("Class:a.py:Child")
        assert len(succs) == 1
        assert succs[0][0] == "Class:a.py:Base"
        assert succs[0][1]["kind"] == RelationKind.EXTENDS.value

    def test_implements(self):
        graph = CodeGraph()
        st = SymbolTable()
        ctx = ResolutionContext(st)

        graph.add_symbol(SymbolNode(
            "Interface:a.java:Runnable", "Runnable", SymbolKind.INTERFACE, "a.java", 1, 3,
        ))
        graph.add_symbol(SymbolNode(
            "Class:a.java:Task", "Task", SymbolKind.CLASS, "a.java", 5, 10,
        ))
        st.add("a.java", "Runnable", "Interface:a.java:Runnable", SymbolKind.INTERFACE)
        st.add("a.java", "Task", "Class:a.java:Task", SymbolKind.CLASS)

        heritage = [RawHeritage(class_name="Task", parent_name="Runnable", kind="implements")]
        process_heritage("a.java", heritage, ctx, graph)

        succs = graph.successors("Class:a.java:Task")
        assert len(succs) == 1
        assert succs[0][1]["kind"] == RelationKind.IMPLEMENTS.value

    def test_unresolved_parent_skipped(self):
        graph = CodeGraph()
        st = SymbolTable()
        ctx = ResolutionContext(st)

        graph.add_symbol(SymbolNode(
            "Class:a.py:Child", "Child", SymbolKind.CLASS, "a.py", 1, 5,
        ))
        st.add("a.py", "Child", "Class:a.py:Child", SymbolKind.CLASS)

        heritage = [RawHeritage(class_name="Child", parent_name="Unknown", kind="extends")]
        process_heritage("a.py", heritage, ctx, graph)

        succs = graph.successors("Class:a.py:Child")
        assert len(succs) == 0


# --- Graph save/load round-trip ---


class TestGraphPersistence:
    def test_save_load_roundtrip(self, tmp_path):
        graph = CodeGraph()
        graph.add_symbol(SymbolNode("f1", "foo", SymbolKind.FUNCTION, "a.py", 1, 10))
        graph.add_symbol(SymbolNode("f2", "bar", SymbolKind.FUNCTION, "b.py", 1, 5))
        graph.add_relationship("f1", "f2", RelationKind.CALLS)

        path = tmp_path / "test.pickle"
        graph.save(path)
        loaded = CodeGraph.load(path)

        assert loaded.node_count == 2
        assert loaded.edge_count == 1
        assert loaded.get_node("f1")["name"] == "foo"
        succs = loaded.successors("f1")
        assert len(succs) == 1
        assert succs[0][0] == "f2"
