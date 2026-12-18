"""
This module is the public package interface for :mod:`pysmard`.

This package wraps SMARD, the electricity market data platform of the
Bundesnetzagentur: generation by source, consumption, forecasts and
day-ahead prices for Germany, Austria and Luxembourg, by control area and
market area, from quarter-hours to years. The implementation lives in
the modules of this package (:mod:`pysmard.client`, the filter table and its
lookups in :mod:`pysmard.filters`, :mod:`pysmard.cli`, ...); the names most
callers need are re-exported here, so ``from pysmard import SMARD`` is
enough. ``pysmard.filters`` is the :func:`~pysmard.filters.filters`
function, not the module.

Exports:
    SMARD: The client.
    SMARDError: An error answer from SMARD.
    Filter: One entry of the filter table.
    FILTERS: The known filters, by id.
    filters: The filter table as a DataFrame.
    find_filters: Look filters up by English or German name.
    filter_id: The id of a filter given by id or name.
    BASE_URL: Root of the files behind SMARD's charts.
    REGIONS: The region codes SMARD serves.
    RESOLUTIONS: The resolutions SMARD serves.
    TIMEZONE: SMARD's time zone (Europe/Berlin).
    SMARD_LIMIT: The request limit the client keeps to (one a second).
    main: Entry point for the ``python-fire`` command-line interface.
"""

from __future__ import annotations  # For postponed evaluation of annotations

from pysmard.cli import main  # For re-exporting the CLI entry point
from pysmard.client import BASE_URL, SMARD, SMARD_LIMIT  # For re-exporting the client
from pysmard.exceptions import SMARDError  # For re-exporting the error class
from pysmard.filters import (
    FILTERS,  # For re-exporting the filter table
    filter_id,  # For re-exporting the id lookup
    filters,  # For re-exporting the table function
    find_filters,  # For re-exporting the name search
)
from pysmard.models import Filter  # For re-exporting the filter record
from pysmard.periods import TIMEZONE  # For re-exporting the time zone
from pysmard.selection import (
    REGIONS,  # For re-exporting the region codes
    RESOLUTIONS,  # For re-exporting the resolutions
)

#: The package version (kept equal to pyproject.toml and CITATION.cff).
__version__ = "0.1.0"

__all__ = [
    "BASE_URL",
    "FILTERS",
    "REGIONS",
    "RESOLUTIONS",
    "SMARD",
    "SMARD_LIMIT",
    "TIMEZONE",
    "Filter",
    "SMARDError",
    "filter_id",
    "filters",
    "find_filters",
    "main",
]
