"""Basic tests for core data structures."""

from code_graph_analysis.graph import CodeGraph
from code_graph_analysis.models import RelationKind, SymbolKind, SymbolNode, make_symbol_id
from code_graph_analysis.resolution import ResolutionContext
from code_graph_analysis.symbol_table import SymbolTable


def test_symbol_table_exact_lookup():
    st = SymbolTable()
    st.add("src/a.py", "foo", "Function:src/a.py:foo", SymbolKind.FUNCTION)
    result = st.lookup_exact("src/a.py", "foo")
    assert result is not None
    assert result.node_id == "Function:src/a.py:foo"


def test_symbol_table_global_lookup():
    st = SymbolTable()
    st.add("src/a.py", "foo", "Function:src/a.py:foo", SymbolKind.FUNCTION)
    st.add("src/b.py", "foo", "Function:src/b.py:foo", SymbolKind.FUNCTION)
    results = st.lookup_global("foo")
    assert len(results) == 2


def test_resolution_same_file():
    st = SymbolTable()
    st.add("a.py", "foo", "Function:a.py:foo", SymbolKind.FUNCTION)
    st.add("b.py", "foo", "Function:b.py:foo", SymbolKind.FUNCTION)
    ctx = ResolutionContext(st)
    result = ctx.resolve("foo", "a.py")
    assert result is not None
    assert result.node_id == "Function:a.py:foo"


def test_resolution_import_scoped():
    st = SymbolTable()
    st.add("models.py", "User", "Class:models.py:User", SymbolKind.CLASS)
    st.add("other.py", "User", "Class:other.py:User", SymbolKind.CLASS)
    ctx = ResolutionContext(st)
    ctx.import_map["app.py"] = {"models.py"}
    result = ctx.resolve("User", "app.py")
    assert result is not None
    assert result.node_id == "Class:models.py:User"


def test_resolution_global_unambiguous():
    st = SymbolTable()
    st.add("utils.py", "helper", "Function:utils.py:helper", SymbolKind.FUNCTION)
    ctx = ResolutionContext(st)
    result = ctx.resolve("helper", "app.py")
    assert result is not None
    assert result.node_id == "Function:utils.py:helper"


def test_resolution_global_ambiguous_returns_none():
    st = SymbolTable()
    st.add("a.py", "foo", "Function:a.py:foo", SymbolKind.FUNCTION)
    st.add("b.py", "foo", "Function:b.py:foo", SymbolKind.FUNCTION)
    ctx = ResolutionContext(st)
    # No import map, two globals -> ambiguous
    result = ctx.resolve("foo", "c.py")
    assert result is None


def test_graph_add_and_query():
    g = CodeGraph()
    g.add_symbol(SymbolNode("f1", "foo", SymbolKind.FUNCTION, "a.py", 1, 10))
    g.add_symbol(SymbolNode("f2", "bar", SymbolKind.FUNCTION, "b.py", 1, 5))
    g.add_relationship("f1", "f2", RelationKind.CALLS)

    assert g.node_count == 2
    assert g.edge_count == 1

    succs = g.successors("f1")
    assert len(succs) == 1
    assert succs[0][0] == "f2"

    preds = g.predecessors("f2")
    assert len(preds) == 1
    assert preds[0][0] == "f1"


def test_graph_find_by_name():
    g = CodeGraph()
    g.add_symbol(SymbolNode("f1", "foo", SymbolKind.FUNCTION, "a.py", 1, 10))
    g.add_symbol(SymbolNode("f2", "foo", SymbolKind.FUNCTION, "b.py", 1, 5))
    results = g.find_by_name("foo")
    assert len(results) == 2


def test_impact_analysis():
    from code_graph_analysis.commands.impact import impact

    g = CodeGraph()
    g.add_symbol(SymbolNode("f1", "handler", SymbolKind.FUNCTION, "api.py", 1, 10))
    g.add_symbol(SymbolNode("f2", "process", SymbolKind.FUNCTION, "core.py", 1, 10))
    g.add_symbol(SymbolNode("f3", "validate", SymbolKind.FUNCTION, "util.py", 1, 10))
    g.add_relationship("f1", "f2", RelationKind.CALLS)
    g.add_relationship("f2", "f3", RelationKind.CALLS)

    # upstream from validate: process (d=1), handler (d=2)
    result = impact(g, "validate", direction="upstream")
    assert result is not None
    assert result.total == 2
    assert len(result.by_depth[1]) == 1
    assert result.by_depth[1][0].name == "process"
    assert len(result.by_depth[2]) == 1
    assert result.by_depth[2][0].name == "handler"

    # downstream from handler: process (d=1), validate (d=2)
    result = impact(g, "handler", direction="downstream")
    assert result is not None
    assert result.total == 2


def test_context():
    from code_graph_analysis.commands.context import context

    g = CodeGraph()
    g.add_symbol(SymbolNode("f1", "caller", SymbolKind.FUNCTION, "a.py", 1, 10))
    g.add_symbol(SymbolNode("f2", "target", SymbolKind.FUNCTION, "b.py", 5, 15))
    g.add_symbol(SymbolNode("f3", "callee", SymbolKind.FUNCTION, "c.py", 1, 10))
    g.add_relationship("f1", "f2", RelationKind.CALLS)
    g.add_relationship("f2", "f3", RelationKind.CALLS)

    result = context(g, "target")
    assert result is not None
    assert "caller" in result
    assert "callee" in result
    assert "b.py:5-15" in result
