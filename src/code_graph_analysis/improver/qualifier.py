"""Bayesian qualifier: GPR + BALD + balance-driven explore/exploit."""

from __future__ import annotations

import numpy as np
from scipy.stats import norm
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, RBF
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


def _binary_entropy(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-12, 1.0 - 1e-12)
    return -p * np.log(p) - (1.0 - p) * np.log(1.0 - p)


class BayesianQualifier:
    """GP-based ranker that selects which symbols to ask the oracle about."""

    MAX_IMBALANCE_RATIO = 2
    N_MC_SAMPLES = 100

    def __init__(self, X: np.ndarray, seed: int = 42) -> None:
        self.X = np.asarray(X, dtype=np.float64)
        self.n_features = self.X.shape[1]
        self.labels: dict[int, int] = {}  # row_idx -> 0 or 1
        self._pipeline: Pipeline | None = None
        self._fitted = False
        self._rng = np.random.RandomState(seed)

    @property
    def class_counts(self) -> tuple[int, int]:
        """Return (n_negatives, n_positives)."""
        n_pos = sum(self.labels.values())
        return len(self.labels) - n_pos, n_pos

    def add_label(self, idx: int, label: int) -> None:
        self.labels[idx] = int(label)
        self._fitted = False

    def _fit(self) -> bool:
        if self._fitted:
            return True
        if len(self.labels) < 2:
            return False
        if len(set(self.labels.values())) < 2:
            return False

        idxs = list(self.labels.keys())
        X_train = self.X[idxs]
        y_train = np.array([self.labels[i] for i in idxs], dtype=np.float64)

        X_train, y_train = self._balance(X_train, y_train)

        self._pipeline = Pipeline([
            ("scaler", StandardScaler()),
            ("gpr", GaussianProcessRegressor(
                kernel=ConstantKernel(1.0) * RBF(length_scale=np.sqrt(self.n_features)),
                n_restarts_optimizer=2,
                alpha=0.1,
                random_state=int(self._rng.randint(0, 2**31)),
            )),
        ])
        self._pipeline.fit(X_train, y_train)
        self._fitted = True
        return True

    def _balance(self, X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        n_pos = int(y.sum())
        n_neg = len(y) - n_pos
        n_min = min(n_pos, n_neg)
        n_max = max(n_pos, n_neg)
        cap = self.MAX_IMBALANCE_RATIO * n_min
        if n_max <= cap:
            return X, y
        minority_label = 1.0 if n_pos < n_neg else 0.0
        minority_idx = np.where(y == minority_label)[0]
        majority_idx = np.where(y != minority_label)[0]
        chosen = self._rng.choice(majority_idx, size=cap, replace=False)
        keep = np.sort(np.concatenate([minority_idx, chosen]))
        return X[keep], y[keep]

    def _gpr_predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Transform through scaler, then GPR predict with return_std."""
        X = np.asarray(X, dtype=np.float64)
        if X.ndim == 1:
            X = X.reshape(1, -1)
        scaler = self._pipeline.named_steps["scaler"]
        X_scaled = scaler.transform(X)
        mean, std = self._pipeline.named_steps["gpr"].predict(X_scaled, return_std=True)
        return mean, np.maximum(std, 1e-6)

    def predict_proba(self, X: np.ndarray | None = None) -> np.ndarray | None:
        """P(needs_improvement) via probit link on GP posterior."""
        if not self._fit():
            return None
        if X is None:
            X = self.X
        mean, std = self._gpr_predict(X)
        return norm.sf(0.5, loc=mean, scale=std)

    def _bald_scores(self, X: np.ndarray | None = None) -> np.ndarray | None:
        """BALD acquisition scores via MC sampling."""
        if not self._fit():
            return None
        if X is None:
            X = self.X
        mean, std = self._gpr_predict(X)
        f_samples = mean + std * self._rng.randn(self.N_MC_SAMPLES, len(mean))
        p_samples = norm.cdf(f_samples - 0.5)
        p_pred = p_samples.mean(axis=0)
        return _binary_entropy(p_pred) - _binary_entropy(p_samples).mean(axis=0)

    def suggest_next(self) -> tuple[int, str]:
        """Return (row_index, strategy) for the next symbol to review.

        Strategy is 'explore' (BALD), 'exploit' (high P), or 'random' (cold start).
        """
        labeled = set(self.labels.keys())
        candidates = [i for i in range(len(self.X)) if i not in labeled]
        if not candidates:
            return -1, "exhausted"

        n_neg, n_pos = self.class_counts

        # Cold start: not enough labels for GP
        if len(self.labels) < 2 or len(set(self.labels.values())) < 2:
            idx = self._rng.choice(candidates)
            return int(idx), "random"

        if n_neg > n_pos:
            scores = self.predict_proba()
            strategy = "exploit"
        else:
            scores = self._bald_scores()
            strategy = "explore"

        if scores is None:
            idx = self._rng.choice(candidates)
            return int(idx), "random"

        candidate_scores = [(i, scores[i]) for i in candidates]
        best = max(candidate_scores, key=lambda x: x[1])
        return best[0], strategy
