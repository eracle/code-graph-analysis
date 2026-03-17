"""Tier 3 git process metrics via a single git log call."""

from __future__ import annotations

import subprocess
import time
from collections import defaultdict
from pathlib import Path

_EMPTY_METRICS = {
    "commit_count": 0,
    "distinct_authors": 0,
    "file_age_days": 0,
    "churn": 0,
    "change_frequency": 0,
}

GIT_METRIC_NAMES = list(_EMPTY_METRICS.keys())

# 90 days in seconds
_90_DAYS = 90 * 24 * 3600


def extract_git_metrics(
    file_paths: list[str],
    repo_root: Path | None = None,
) -> dict[str, dict]:
    """Extract git process metrics for a set of file paths.

    Runs a single ``git log --format --numstat`` and parses it into per-file
    metrics. Returns all zeros for files not in git history.

    Args:
        file_paths: Relative file paths (as stored in the graph).
        repo_root: Repository root directory.

    Returns:
        Mapping of file_path to metrics dict.
    """
    root = repo_root or Path.cwd()
    result: dict[str, dict] = {fp: dict(_EMPTY_METRICS) for fp in file_paths}

    try:
        proc = subprocess.run(
            ["git", "log", "--format=COMMIT %H %ae %at", "--numstat"],
            capture_output=True,
            text=True,
            cwd=str(root),
            timeout=60,
        )
        if proc.returncode != 0:
            return result
    except (OSError, subprocess.TimeoutExpired):
        return result

    # Per-file accumulators
    commits: dict[str, list[tuple[str, int]]] = defaultdict(list)  # path -> [(author, timestamp)]
    adds: dict[str, int] = defaultdict(int)
    dels: dict[str, int] = defaultdict(int)
    recent_commits: dict[str, int] = defaultdict(int)
    recent_churn: dict[str, int] = defaultdict(int)

    now = time.time()
    cutoff = now - _90_DAYS
    paths_set = set(file_paths)

    current_author = ""
    current_ts = 0

    for line in proc.stdout.splitlines():
        if line.startswith("COMMIT "):
            parts = line.split(" ", 3)
            if len(parts) >= 4:
                current_author = parts[2]
                try:
                    current_ts = int(parts[3])
                except ValueError:
                    current_ts = 0
            continue

        if not line or line.startswith(" "):
            continue

        # numstat line: added\tdeleted\tpath
        parts = line.split("\t", 2)
        if len(parts) != 3:
            continue

        added_str, deleted_str, path = parts
        if path not in paths_set:
            continue

        try:
            added = int(added_str)
            deleted = int(deleted_str)
        except ValueError:
            continue  # binary file shows '-'

        commits[path].append((current_author, current_ts))
        adds[path] += added
        dels[path] += deleted

        if current_ts >= cutoff:
            recent_commits[path] += 1
            recent_churn[path] += added + deleted

    for fp in file_paths:
        if fp not in commits:
            continue
        entries = commits[fp]
        authors = {a for a, _ in entries}
        timestamps = [ts for _, ts in entries]
        oldest = min(timestamps) if timestamps else now
        age_days = max(int((now - oldest) / 86400), 0)

        result[fp] = {
            "commit_count": len(entries),
            "distinct_authors": len(authors),
            "file_age_days": age_days,
            "churn": recent_churn.get(fp, 0),
            "change_frequency": recent_commits.get(fp, 0),
        }

    return result
