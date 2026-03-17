"""Tests for Phase 2 improver: source metrics, git metrics, strategy fixes."""

from __future__ import annotations

import textwrap
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from code_graph_analysis.improver.source_metrics import (
    SOURCE_METRIC_NAMES,
    extract_all_source_metrics,
)
from code_graph_analysis.improver.git_metrics import (
    GIT_METRIC_NAMES,
    extract_git_metrics,
)
from code_graph_analysis.improver.qualifier import BayesianQualifier


# --- Source metrics ---


class TestSourceMetricsPython:
    def test_simple_function(self, tmp_path):
        code = textwrap.dedent("""\
            def foo(x, y):
                if x > 0:
                    for i in range(y):
                        if i % 2 == 0:
                            return i
                return -1
        """)
        f = tmp_path / "mod.py"
        f.write_text(code)
        nodes = [("n1", {"file_path": "mod.py", "start_line": 1, "end_line": 6})]
        result = extract_all_source_metrics(nodes, repo_root=tmp_path)
        m = result["n1"]
        assert m["parameter_count"] == 2
        assert m["cyclomatic_complexity"] >= 3  # if + for + if
        assert m["return_count"] == 2
        assert m["nesting_depth"] >= 2
        assert m["has_try_catch"] == 0.0

    def test_try_except(self, tmp_path):
        code = textwrap.dedent("""\
            def bar(self, data):
                try:
                    x = data[0]
                    return x
                except IndexError:
                    return None
        """)
        f = tmp_path / "mod.py"
        f.write_text(code)
        nodes = [("n1", {"file_path": "mod.py", "start_line": 1, "end_line": 6})]
        result = extract_all_source_metrics(nodes, repo_root=tmp_path)
        m = result["n1"]
        assert m["has_try_catch"] == 1.0
        assert m["parameter_count"] == 1  # self excluded

    def test_self_cls_excluded(self, tmp_path):
        code = "def method(self, cls, a, b):\n    pass\n"
        f = tmp_path / "mod.py"
        f.write_text(code)
        nodes = [("n1", {"file_path": "mod.py", "start_line": 1, "end_line": 2})]
        result = extract_all_source_metrics(nodes, repo_root=tmp_path)
        # self and cls excluded
        assert result["n1"]["parameter_count"] == 2


class TestSourceMetricsJS:
    def test_brace_function(self, tmp_path):
        code = textwrap.dedent("""\
            function process(data, options) {
                if (data.length > 0) {
                    for (let i = 0; i < data.length; i++) {
                        const item = data[i];
                        if (item.valid && item.active) {
                            return item;
                        }
                    }
                }
                return null;
            }
        """)
        f = tmp_path / "mod.js"
        f.write_text(code)
        nodes = [("n1", {"file_path": "mod.js", "start_line": 1, "end_line": 11})]
        result = extract_all_source_metrics(nodes, repo_root=tmp_path)
        m = result["n1"]
        assert m["parameter_count"] == 2
        assert m["cyclomatic_complexity"] >= 3  # if + for + if + &&
        assert m["nesting_depth"] >= 3
        assert m["return_count"] == 2
        assert m["local_variable_count"] >= 2  # let + const

    def test_try_catch_js(self, tmp_path):
        code = "function f() {\n  try { x(); } catch(e) { return; }\n}\n"
        f = tmp_path / "mod.ts"
        f.write_text(code)
        nodes = [("n1", {"file_path": "mod.ts", "start_line": 1, "end_line": 3})]
        result = extract_all_source_metrics(nodes, repo_root=tmp_path)
        assert result["n1"]["has_try_catch"] == 1.0


class TestSourceMetricsEdgeCases:
    def test_missing_file(self, tmp_path):
        nodes = [("n1", {"file_path": "missing.py", "start_line": 1, "end_line": 5})]
        result = extract_all_source_metrics(nodes, repo_root=tmp_path)
        assert result["n1"]["cyclomatic_complexity"] == 0

    def test_unknown_language(self, tmp_path):
        f = tmp_path / "data.xyz"
        f.write_text("some content\n")
        nodes = [("n1", {"file_path": "data.xyz", "start_line": 1, "end_line": 1})]
        result = extract_all_source_metrics(nodes, repo_root=tmp_path)
        assert result["n1"]["cyclomatic_complexity"] == 0

    def test_no_line_info(self, tmp_path):
        nodes = [("n1", {"file_path": "mod.py"})]
        result = extract_all_source_metrics(nodes, repo_root=tmp_path)
        assert result["n1"]["cyclomatic_complexity"] == 0

    def test_file_caching(self, tmp_path):
        code = "def a():\n    pass\ndef b():\n    pass\n"
        f = tmp_path / "shared.py"
        f.write_text(code)
        nodes = [
            ("n1", {"file_path": "shared.py", "start_line": 1, "end_line": 2}),
            ("n2", {"file_path": "shared.py", "start_line": 3, "end_line": 4}),
        ]
        result = extract_all_source_metrics(nodes, repo_root=tmp_path)
        assert "n1" in result and "n2" in result


# --- Git metrics ---


class TestGitLogParser:
    def test_known_output(self, tmp_path):
        fake_output = (
            "COMMIT abc123 alice@x.com 1700000000\n"
            "10\t5\tsrc/foo.py\n"
            "3\t1\tsrc/bar.py\n"
            "\n"
            "COMMIT def456 bob@x.com 1700100000\n"
            "2\t0\tsrc/foo.py\n"
        )
        with patch("subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = fake_output
            result = extract_git_metrics(
                ["src/foo.py", "src/bar.py", "src/missing.py"],
                repo_root=tmp_path,
            )

        assert result["src/foo.py"]["commit_count"] == 2
        assert result["src/foo.py"]["distinct_authors"] == 2
        assert result["src/bar.py"]["commit_count"] == 1
        assert result["src/bar.py"]["distinct_authors"] == 1
        assert result["src/missing.py"]["commit_count"] == 0

    def test_git_failure_returns_zeros(self, tmp_path):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value.returncode = 128
            mock_run.return_value.stdout = ""
            result = extract_git_metrics(["src/foo.py"], repo_root=tmp_path)

        assert result["src/foo.py"]["commit_count"] == 0


# --- Cold start ordering ---


class TestColdStartOrdering:
    def test_high_complexity_first(self):
        # Feature layout: [fan_in, fan_out, fan_ratio, is_leaf, is_root,
        #                   loc, pagerank, betweenness, clustering_coeff, ...]
        names = [
            "fan_in", "fan_out", "fan_ratio", "is_leaf", "is_root",
            "loc", "pagerank", "betweenness", "clustering_coeff",
        ]
        # Row 0: trivial (small LOC, no fan_out, low pagerank)
        # Row 1: complex (high LOC, high fan_out, high pagerank)
        X = np.array([
            [0, 0, 0, 1, 1, 5, 0.001, 0, 0],
            [3, 8, 0.375, 0, 0, 200, 0.05, 0.1, 0],
        ])
        q = BayesianQualifier(X=X, feature_names=names)
        idx, strategy = q.suggest_next()
        assert strategy == "cold_start"
        assert idx == 1  # the complex symbol

    def test_cold_start_not_random_rng(self):
        """Cold start should be deterministic given same seed, not purely random."""
        names = ["fan_in", "fan_out", "fan_ratio", "is_leaf", "is_root",
                 "loc", "pagerank", "betweenness", "clustering_coeff"]
        X = np.array([
            [0, 0, 0, 1, 1, 2, 0.001, 0, 0],
            [1, 5, 0.2, 0, 0, 100, 0.03, 0.05, 0],
            [2, 10, 0.2, 0, 0, 300, 0.08, 0.1, 0],
        ])
        q1 = BayesianQualifier(X=X, seed=42, feature_names=names)
        q2 = BayesianQualifier(X=X, seed=42, feature_names=names)
        assert q1.suggest_next() == q2.suggest_next()


# --- Batch mode ---


class TestBatchMode:
    def test_batch_returns_correct_count(self):
        names = ["f0", "f1", "f2"]
        X = np.random.RandomState(0).randn(20, 3)
        q = BayesianQualifier(X=X, feature_names=names)
        batch = q.suggest_next_batch(5)
        assert len(batch) == 5
        # All indices should be unique
        idxs = [i for i, _ in batch]
        assert len(set(idxs)) == 5

    def test_batch_exhausted(self):
        names = ["f0"]
        X = np.array([[1.0], [2.0]])
        q = BayesianQualifier(X=X, feature_names=names)
        q.add_label(0, 0)
        q.add_label(1, 1)
        batch = q.suggest_next_batch(3)
        assert batch[0][0] == -1

    def test_batch_with_trained_model(self):
        names = ["f0", "f1"]
        rng = np.random.RandomState(42)
        X = rng.randn(30, 2)
        q = BayesianQualifier(X=X, feature_names=names)
        # Add enough labels to pass cold start + min explore
        for i in range(8):
            q.add_label(i, i % 2)
        batch = q.suggest_next_batch(5)
        assert len(batch) == 5
        idxs = [i for i, _ in batch]
        assert all(i not in q.labels for i in idxs)


# --- Strategy transitions ---


class TestStrategyTransitions:
    def test_min_explore_phase(self):
        names = ["f0", "f1"]
        X = np.random.RandomState(0).randn(20, 2)
        q = BayesianQualifier(X=X, feature_names=names)
        # Add 2 labels (1 pos, 1 neg) -> GP can fit but should still explore
        q.add_label(0, 0)
        q.add_label(1, 1)
        _, strategy = q.suggest_next()
        assert strategy == "explore"

    def test_exploit_after_min_explore(self):
        names = ["f0", "f1"]
        X = np.random.RandomState(0).randn(20, 2)
        q = BayesianQualifier(X=X, seed=123, feature_names=names)
        # Add MIN_EXPLORE_LABELS labels with more negatives
        for i in range(q.MIN_EXPLORE_LABELS):
            q.add_label(i, 0 if i < q.MIN_EXPLORE_LABELS - 1 else 1)
        # With many negatives and few positives, primary mode is exploit
        # (though 20% might be explore due to randomness)
        strategies = set()
        for _ in range(20):
            q._fitted = False  # force refit to vary random state
            _, s = q.suggest_next()
            strategies.add(s)
        assert "exploit" in strategies


# --- Feature matrix shape ---


class TestFeatureMatrixShape:
    def test_includes_all_tiers(self):
        """Verify feature_names includes source + git metric names."""
        assert len(SOURCE_METRIC_NAMES) == 6
        assert len(GIT_METRIC_NAMES) == 5
