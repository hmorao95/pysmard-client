"""This module finds the last stored date of a CSV, where :meth:`pysmard.SMARD.update_csv` resumes."""

from __future__ import annotations  # For postponed evaluation of annotations

from typing import TYPE_CHECKING  # For type-only imports

import pandas as pd  # For reading the stored dates

if TYPE_CHECKING:
    from pathlib import Path  # For the CSV path type


def _last_date(path: Path) -> pd.Timestamp | None:
    """
    This function returns the last stored date of the series that lags most in a CSV.

    Args:
        path (Path): The CSV.

    Returns:
        pd.Timestamp | None: The earliest of the series' last dates (UTC), or
        ``None`` for a missing or empty file.

    Raises:
        ValueError: If the file has no ``filter`` and ``date`` columns.
    """
    if not path.exists() or not path.stat().st_size:
        return None
    header = pd.read_csv(path, nrows=0).columns
    if not {"filter", "date"} <= set(header):
        msg = f"{path} has no 'filter' and 'date' columns; is it a SMARD extract?"
        raise ValueError(msg)
    stored = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    stored = stored.dropna(subset=["filter", "date"])
    if stored.empty:
        return None
    dates = pd.to_datetime(stored["date"], format="ISO8601", utc=True)
    groups = [stored[c] for c in ("filter", "region", "resolution") if c in stored]
    return dates.groupby(groups).max().min()
