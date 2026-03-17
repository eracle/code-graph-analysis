"""Improver state: persistence and management."""

from __future__ import annotations

import pickle
from dataclasses import dataclass, field
from pathlib import Path

from ..graph import DEFAULT_STORAGE_DIR
from .qualifier import BayesianQualifier

DEFAULT_IMPROVER_FILE = "improver.pickle"


@dataclass
class ImproverState:
    qualifier: BayesianQualifier
    symbol_ids: list[str]
    feature_names: list[str]
    reasons: dict[int, str] = field(default_factory=dict)
    graph_path: str = ""
    version: int = 2

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump(self, f, protocol=pickle.HIGHEST_PROTOCOL)

    @classmethod
    def load(cls, path: Path) -> ImproverState:
        with open(path, "rb") as f:
            return pickle.load(f)

    def symbol_index(self, symbol_id: str) -> int | None:
        """Find row index for a symbol ID."""
        try:
            return self.symbol_ids.index(symbol_id)
        except ValueError:
            return None


def default_improver_path(base: Path | None = None) -> Path:
    if base is None:
        base = Path.cwd()
    return base.resolve() / DEFAULT_STORAGE_DIR / DEFAULT_IMPROVER_FILE
