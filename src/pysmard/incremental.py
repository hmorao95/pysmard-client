"""This module reads the dates each series of a stored CSV covers, from which :meth:`pysmard.SMARD.update_csv` resumes."""

from __future__ import annotations  # For postponed evaluation of annotations

from typing import TYPE_CHECKING  # For type-only imports

import pandas as pd  # For reading the stored dates

if TYPE_CHECKING:
    from pathlib import Path  # For the CSV path type

#: The columns that name a series: with the date, the key of a stored extract.
_SERIES = ["filter", "region", "resolution"]


def _spans(path: Path) -> pd.DataFrame:
    """
    This function returns the first and last stored date of each series in a CSV.

    The last date is that of the last *value*: a file kept with
    ``keep_missing`` also holds intervals SMARD has no value for yet, up to 31
    December in daily data, and those must be asked for again.

    Args:
        path (Path): The CSV.

    Returns:
        pd.DataFrame: ``first`` and ``last`` (UTC), one row per series, indexed
        by filter id, region and resolution; ``last`` is missing for a series
        without any value. No rows for a missing or empty file.

    Raises:
        ValueError: If the file has no ``filter`` and ``date`` columns.
    """
    if not path.exists() or not path.stat().st_size:
        return pd.DataFrame(columns=["first", "last"])
    stored = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    if not {"filter", "date"} <= set(stored.columns):
        msg = f"{path} has no 'filter' and 'date' columns; is it a SMARD extract?"
        raise ValueError(msg)
    # A column that is missing becomes empty here; update_frame reports it.
    stored = stored.reindex(columns=[*_SERIES, "date", "value"])
    stored = stored.dropna(subset=["filter", "date"])
    stored["filter"] = pd.to_numeric(stored["filter"])
    stored["first"] = pd.to_datetime(stored["date"], format="ISO8601", utc=True)
    stored["last"] = stored["first"].where(stored["value"].notna())
    series = stored.groupby(_SERIES, dropna=False)
    return series.agg({"first": "min", "last": "max"})
