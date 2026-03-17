"""Tests for the MCP server tools."""

import json
import tempfile
from pathlib import Path

import pytest

from code_graph_analysis.graph import CodeGraph
from code_graph_analysis.models import RelationKind, SymbolKind, SymbolNode


@pytest.fixture
def sample_graph(tmp_path):
    """Build a small graph with known symbols and edges."""
    g = CodeGraph()
    g.add_symbol(SymbolNode(
        id="Function:app.py:main",
        name="main",
        kind=SymbolKind.FUNCTION,
        file_path="app.py",
        start_line=1,
        end_line=10,
    ))
    g.add_symbol(SymbolNode(
        id="Function:app.py:helper",
        name="helper",
        kind=SymbolKind.FUNCTION,
        file_path="app.py",
        start_line=12,
        end_line=20,
    ))
    g.add_symbol(SymbolNode(
        id="Class:models.py:User",
        name="User",
        kind=SymbolKind.CLASS,
        file_path="models.py",
        start_line=1,
        end_line=30,
    ))
    g.add_symbol(SymbolNode(
        id="Method:models.py:validate",
        name="validate",
        kind=SymbolKind.METHOD,
        file_path="models.py",
        start_line=15,
        end_line=25,
    ))
    # main -> helper -> validate
    g.add_relationship("Function:app.py:main", "Function:app.py:helper", RelationKind.CALLS)
    g.add_relationship("Function:app.py:helper", "Method:models.py:validate", RelationKind.CALLS)
    # User has_method validate
    g.add_relationship("Class:models.py:User", "Method:models.py:validate", RelationKind.HAS_METHOD)

    graph_path = tmp_path / "graph.pickle"
    g.save(graph_path)
    return str(graph_path)


@pytest.fixture
def server(sample_graph):
    from code_graph_analysis.mcp_server import create_server
    return create_server(graph_path=sample_graph)


def _call_tool(server, name, arguments=None):
    """Call an MCP tool synchronously and return the parsed result."""
    import asyncio

    async def _run():
        result = await server.call_tool(name, arguments or {})
        # result is a sequence of content blocks; first one has text
        if isinstance(result, dict):
            return result
        text = result[0].text
        return json.loads(text)

    return asyncio.run(_run())


class TestSearch:
    def test_search_finds_symbols(self, server):
        result = _call_tool(server, "search", {"pattern": "main"})
        assert result["count"] == 1
        assert result["results"][0]["name"] == "main"

    def test_search_case_insensitive(self, server):
        result = _call_tool(server, "search", {"pattern": "USER"})
        assert result["count"] == 1
        assert result["results"][0]["name"] == "User"

    def test_search_no_results(self, server):
        result = _call_tool(server, "search", {"pattern": "nonexistent"})
        assert result["count"] == 0
        assert result["results"] == []

    def test_search_respects_limit(self, server):
        result = _call_tool(server, "search", {"pattern": "a", "limit": 1})
        assert result["count"] == 1
        assert result["truncated"] is True

    def test_search_includes_hint(self, server):
        result = _call_tool(server, "search", {"pattern": "main"})
        assert "hint" in result


class TestSymbolContext:
    def test_context_returns_callers_and_callees(self, server):
        result = _call_tool(server, "symbol_context", {"symbol": "helper"})
        assert result["symbol"]["name"] == "helper"
        assert len(result["callers"]) == 1
        assert result["callers"][0]["name"] == "main"
        assert len(result["callees"]) == 1
        assert result["callees"][0]["name"] == "validate"

    def test_context_not_found(self, server):
        result = _call_tool(server, "symbol_context", {"symbol": "missing"})
        assert "error" in result
        assert "hint" in result

    def test_context_includes_hint(self, server):
        result = _call_tool(server, "symbol_context", {"symbol": "main"})
        assert "hint" in result


class TestImpactAnalysis:
    def test_upstream_impact(self, server):
        result = _call_tool(server, "impact_analysis", {"symbol": "validate"})
        assert result["target"]["name"] == "validate"
        assert result["direction"] == "upstream"
        assert result["total"] > 0
        # helper and User are direct callers (d=1)
        d1_names = [e["name"] for e in result["by_depth"]["1"]]
        assert "helper" in d1_names

    def test_downstream_impact(self, server):
        result = _call_tool(server, "impact_analysis", {
            "symbol": "main",
            "direction": "downstream",
        })
        assert result["direction"] == "downstream"
        assert result["total"] > 0

    def test_impact_not_found(self, server):
        result = _call_tool(server, "impact_analysis", {"symbol": "missing"})
        assert "error" in result
        assert "hint" in result


class TestGraphStats:
    def test_stats_shape(self, server):
        result = _call_tool(server, "graph_stats")
        assert "nodes" in result
        assert "edges" in result
        assert "by_kind" in result
        assert result["nodes"] == 4
        assert result["edges"] == 3


class TestGraphNotFound:
    def test_tools_return_error_when_no_graph(self):
        from code_graph_analysis.mcp_server import create_server
        server = create_server(graph_path="/nonexistent/graph.pickle")

        for tool_name, args in [
            ("search", {"pattern": "x"}),
            ("symbol_context", {"symbol": "x"}),
            ("impact_analysis", {"symbol": "x"}),
            ("graph_stats", {}),
        ]:
            result = _call_tool(server, tool_name, args)
            assert "error" in result, f"{tool_name} should return error"
            assert "hint" in result, f"{tool_name} should include hint"
