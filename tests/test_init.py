"""This module tests the package interface: exports and versions."""

from __future__ import annotations  # For postponed evaluation of annotations

from pathlib import Path  # For the repository root

import pysmard  # For the package's version and exports
from pysmard import cli, client  # For the CLI and client modules
from pysmard.filters import filters as filters_function  # For the identity check


def test_version_matches_citation() -> None:
    """This function checks that pyproject.toml, CITATION.cff, the README and ``__version__`` agree."""
    root = Path(__file__).resolve().parents[1]
    pyproject = (root / "pyproject.toml").read_text("utf-8")
    citation = (root / "CITATION.cff").read_text("utf-8")
    readme = (root / "README.md").read_text("utf-8")
    version = pyproject.split('version = "', 1)[1].split('"', 1)[0]
    assert f'version: "{version}"' in citation
    assert f"(v{version})" in readme
    assert pysmard.__version__ == version


def test_exports() -> None:
    """This function checks that the package exports the same names as before the move to modules."""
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
    """This function checks that ``pysmard.filters`` is the table function, as before, not the module."""
    assert pysmard.filters is filters_function


def test_reexports() -> None:
    """This function checks that the package re-exports the client."""
    assert pysmard.SMARD is client.SMARD
