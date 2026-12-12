"""Tests for ``python -m pysmard``."""

from __future__ import annotations

import os
import subprocess  # ruff: ignore[suspicious-subprocess-import] - runs python -m pysmard --help
import sys
from pathlib import Path

from pysmard import __main__ as entry
from pysmard import cli

ROOT = Path(__file__).resolve().parents[1]


def test_main_module_runs_cli() -> None:
    """Python -m pysmard runs the console-script entry point."""
    assert vars(entry)["cli"] is cli.cli


def test_python_dash_m_help() -> None:
    """Python -m pysmard --help shows the commands and exits 0."""
    result = subprocess.run(
        [sys.executable, "-m", "pysmard", "--help"],
        capture_output=True,
        text=True,
        check=False,
        env={
            "PAGER": "cat",
            "PYTHONPATH": str(ROOT / "src"),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        },
        timeout=120,
    )
    assert result.returncode == 0
    assert "smard" in result.stdout + result.stderr
