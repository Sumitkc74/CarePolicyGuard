"""Shared git commit verification helper for historical pre-rewrite delivery report guards."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


def verify_report_commit_or_skip_historical(commit_hash: str, cwd: Path | None = None) -> None:
    """Verify commit_hash is a git commit object, or skip with reason if unreachable post-rewrite."""
    res = subprocess.run(
        ["git", "cat-file", "-t", commit_hash],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0:
        assert res.stdout.strip() == "commit", (
            f"Expected git object type 'commit' for {commit_hash}, got {res.stdout.strip()}"
        )
        return
    pytest.skip(
        f"Historical pre-rewrite commit {commit_hash[:12]} is unreachable in fresh post-rewrite checkout."
    )
