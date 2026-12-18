"""This module turns SMARD's answers into frames: the typed long frame, its rows from chart and table chunks, the tidy shape. No HTTP."""

from __future__ import annotations  # For postponed evaluation of annotations

from typing import TYPE_CHECKING, Any  # For type-only imports and loose JSON

import pandas as pd  # For the frames built

# Shared plumbing of the wrappers (logging, throttle, retries, CLI, frames).
from wrapkit.frames import as_polars as _to_polars  # For the polars conversion
from wrapkit.frames import empty_tidy, tidy_frame  # For the tidy shape

from pysmard.exceptions import SMARDError  # For a chunk without series
from pysmard.filters import FILTERS  # For the filter names and units
from pysmard.periods import TIMEZONE  # For the local dates

if TYPE_CHECKING:
    # Imported only for type checking; these names are used purely in annotations.
    from collections.abc import Mapping  # For answer mappings in annotations

    # polars is an optional extra, imported lazily at runtime (as_polars).
    import polars as pl  # For the polars return type

# A chart value is a pair: [milliseconds, value or null].
_PAIR = 2

# Columns of the long frame.
_COLUMNS = [
    "date",
    "date_local",
    "filter",
    "filter_name",
    "region",
    "resolution",
    "value",
    "unit",
]

# The dimensions of the tidy shape, and the key of a stored extract.
_TIDY_DIMS = ["filter", "filter_name", "region", "resolution"]
_KEYS = ["filter", "region", "resolution", "date"]


# --------------------------------------------------------------------------- #
# Answer parsing
# --------------------------------------------------------------------------- #
def _empty() -> pd.DataFrame:
    """
    This function returns an empty long frame with the right columns and dtypes.

    Returns:
        pd.DataFrame: No rows.
    """
    return _typed(pd.DataFrame(columns=_COLUMNS))


def _typed(frame: pd.DataFrame) -> pd.DataFrame:
    """
    This function gives a long frame its dtypes and row order.

    Args:
        frame (pd.DataFrame): Rows with a ``ms`` column or a ``date`` column
            in UTC, and the other columns of :data:`_COLUMNS`; further
            columns are kept after them.

    Returns:
        pd.DataFrame: ``date`` (UTC), ``date_local`` (Europe/Berlin),
        ``filter`` (``Int64``), text columns as ``string``, ``value`` as
        ``float64``; sorted by filter, region, resolution and date.
    """
    out = frame.copy()
    if "ms" in out.columns:
        out["date"] = pd.to_datetime(out.pop("ms").astype("int64"), unit="ms", utc=True)
    out["date"] = pd.to_datetime(out["date"], utc=True).astype("datetime64[ns, UTC]")
    out["date_local"] = out["date"].dt.tz_convert(TIMEZONE)
    out["filter"] = pd.to_numeric(out["filter"]).astype("Int64")
    for col in ("filter_name", "region", "resolution", "unit"):
        out[col] = out[col].astype("string")
    out["value"] = pd.to_numeric(out["value"], errors="coerce").astype("float64")
    extra = [c for c in out.columns if c not in _COLUMNS]
    out = out[[*_COLUMNS, *extra]]
    order = ["filter", "region", "resolution", "date"]
    return out.sort_values(order, kind="stable").reset_index(drop=True)


def _meta(fid: int) -> tuple[str | None, str | None]:
    """
    This function returns the English name and unit of a filter id.

    Args:
        fid (int): The id.

    Returns:
        tuple[str | None, str | None]: Name and unit; ``None`` for an id not
        in :data:`FILTERS`.
    """
    known = FILTERS.get(fid)
    return (known.name, known.unit) if known else (None, None)


def _series_rows(
    payload: Mapping[str, Any], fid: int, region: str, resolution: str
) -> list[dict[str, Any]]:
    """
    This function turns one chart chunk into rows.

    Args:
        payload (Mapping[str, Any]): The decoded chunk.
        fid (int): Its filter id.
        region (str): Its region.
        resolution (str): Its resolution.

    Returns:
        list[dict[str, Any]]: One dict per ``[ms, value]`` pair; the value is
        ``None`` where SMARD has none (yet).

    Raises:
        SMARDError: If the chunk has no ``series`` list.
    """
    series = payload.get("series")
    if not isinstance(series, list):
        msg = (
            f"SMARD: chunk of filter {fid}, {region}, {resolution} has no series list."
        )
        raise SMARDError(msg)
    name, unit = _meta(fid)
    return [
        {
            "ms": pair[0],
            "filter": fid,
            "filter_name": name,
            "region": region,
            "resolution": resolution,
            "value": pair[1],
            "unit": unit,
        }
        for pair in series
        if isinstance(pair, list) and len(pair) == _PAIR and pair[0] is not None
    ]


def _table_rows(blocks: list[Any], fid: int, region: str) -> list[dict[str, Any]]:
    """
    This function turns the ``series`` of a quarter-hour table chunk into rows.

    Args:
        blocks (list[Any]): The chunk's ``series`` list.
        fid (int): Its filter id.
        region (str): Its region.

    Returns:
        list[dict[str, Any]]: One dict per value and version, with the
        version's name under ``version``.
    """
    label, unit = _meta(fid)
    return [
        {
            "ms": item["timestamp"],
            "filter": fid,
            "filter_name": label,
            "region": region,
            "resolution": "quarterhour",
            "value": version.get("value"),
            "unit": unit,
            "version": version.get("name"),
        }
        for block in blocks
        if isinstance(block, dict)
        for item in block.get("values") or []
        if isinstance(item, dict) and item.get("timestamp") is not None
        for version in item.get("versions") or []
        if isinstance(version, dict)
    ]


def _to_tidy(frame: pd.DataFrame) -> pd.DataFrame:
    """
    This function puts a long frame into the tidy shape shared with the sibling wrappers.

    wrapkit's ``tidy_frame`` wants naive dates, so the UTC dates are made
    naive for it and get their zone back afterwards.

    Args:
        frame (pd.DataFrame): From :func:`_typed`.

    Returns:
        pd.DataFrame: ``date`` (UTC), ``filter``, ``filter_name``, ``region``,
        ``resolution``, ``value`` and ``unit``.
    """
    if frame.empty:
        tidy = empty_tidy(_TIDY_DIMS)
    else:
        naive = frame.assign(date=frame["date"].dt.tz_localize(None))
        tidy = tidy_frame(naive, _TIDY_DIMS)
    tidy["date"] = tidy["date"].dt.tz_localize("UTC")
    return tidy


def _finish(
    frame: pd.DataFrame, *, tidy: bool, as_polars: bool
) -> pd.DataFrame | pl.DataFrame:
    """
    This function applies the output options.

    Args:
        frame (pd.DataFrame): From :func:`_typed`.
        tidy (bool): Return the tidy shape.
        as_polars (bool): Return a polars DataFrame.

    Returns:
        pd.DataFrame | pl.DataFrame: The result.
    """
    out = _to_tidy(frame) if tidy else frame
    return _to_polars(out, "pysmard-client") if as_polars else out
