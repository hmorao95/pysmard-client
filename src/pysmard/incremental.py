"""This module reads which series a stored extract holds and the dates they cover, from which :meth:`pysmard.SMARD.update_csv` resumes."""

from __future__ import annotations  # For postponed evaluation of annotations

from typing import TYPE_CHECKING  # For type-only imports

import pandas as pd  # For reading the stored dates

from pysmard.filters import LOAD, LOAD_FORECAST  # For telling load from its forecast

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


def _refuse_forecast(
    stored: pd.DataFrame, asked: list[int], region: str, resolution: str, name: object
) -> None:
    """
    This function refuses to add measured grid load to an extract that holds its forecast instead.

    Up to version 0.1.0 the name "Netzlast" gave the forecast, so such an
    extract was most likely meant to hold the measured load.

    Args:
        stored (pd.DataFrame): The extract, or one row per series of it, with
            the columns of :data:`_SERIES`.
        asked (list[int]): The filters asked for.
        region (str): The region asked for.
        resolution (str): The resolution asked for.
        name (object): What to call the extract in the message.

    Raises:
        ValueError: If the measured load is asked for without the forecast, the
            extract does not hold it, and holds the forecast alone.
    """
    keys = stored.reindex(columns=_SERIES).dropna().drop_duplicates()
    ids = pd.to_numeric(keys["filter"], errors="coerce")
    places = keys.set_index(["region", "resolution"]).index
    load = set(places[(ids == LOAD).to_numpy()])
    forecast = set(places[(ids == LOAD_FORECAST).to_numpy()])
    if (
        LOAD in asked
        and LOAD_FORECAST not in asked
        and (region, resolution) not in load
        and forecast - load
    ):
        msg = (
            f"{name} holds the forecast grid load (filter {LOAD_FORECAST}), not the "
            f"measured load asked for (filter {LOAD}). Up to version 0.1.0 the name "
            f"'Netzlast' gave the forecast. Delete it and fetch the whole range "
            f"again. To go on with the forecast, ask for {LOAD_FORECAST}; to keep "
            f"both in one file, ask for '{LOAD},{LOAD_FORECAST}'."
        )
        raise ValueError(msg)
