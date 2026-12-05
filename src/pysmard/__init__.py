"""
Public package interface for :mod:`pysmard`.

This package wraps SMARD, the electricity market data platform of the
Bundesnetzagentur: generation by source, consumption, forecasts and
day-ahead prices for Germany, Austria and Luxembourg, by control area and
market area, from quarter-hours to years. The implementation lives in
:mod:`pysmard.core` (the filter table in :mod:`pysmard.filters`); the names
most callers need are re-exported here, so ``from pysmard import SMARD`` is
enough.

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

from __future__ import annotations

from pysmard.core import (
    BASE_URL,
    FILTERS,
    REGIONS,
    RESOLUTIONS,
    SMARD,
    SMARD_LIMIT,
    TIMEZONE,
    Filter,
    SMARDError,
    filter_id,
    filters,
    find_filters,
    main,
)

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
