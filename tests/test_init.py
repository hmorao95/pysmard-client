"""Tests for the package interface: exports and versions."""

from __future__ import annotations

from pathlib import Path

import pysmard
from pysmard import cli


def test_version_matches_citation() -> None:
    """pyproject.toml, CITATION.cff and ``__version__`` agree."""
    root = Path(__file__).resolve().parents[1]
    pyproject = (root / "pyproject.toml").read_text("utf-8")
    citation = (root / "CITATION.cff").read_text("utf-8")
    version = pyproject.split('version = "', 1)[1].split('"', 1)[0]
    assert f'version: "{version}"' in citation
    assert pysmard.__version__ == version


def test_exports() -> None:
    """The package exports the same names as before the move to modules."""
    assert sorted(pysmard.__all__) == [
        "BASE_URL",
        "FILTERS",
        "Filter",
        "REGIONS",
        "RESOLUTIONS",
        "SMARD",
        "SMARDError",
        "SMARD_LIMIT",
        "TIMEZONE",
        "filter_id",
        "filters",
        "find_filters",
        "main",
    ]
    assert pysmard.main is cli.cli


def test_filters_is_the_function() -> None:
    """``pysmard.filters`` is the table function, as before, not the module."""
    from pysmard.filters import filters  # ruff: ignore[import-outside-top-level] - the module, by path

    assert pysmard.filters is filters
