"""This module handles date bounds in Europe/Berlin time, millisecond timestamps and the chunks that cover a date range. No HTTP."""

from __future__ import annotations  # For postponed evaluation of annotations

import datetime as dt  # For dates passed as start/end
import re  # For reading date-only bounds
from typing import cast  # For the timestamp argument cast

import pandas as pd  # For the bounds and timestamps

#: The time zone of SMARD's charts (and of its day, week, month and year).
TIMEZONE = "Europe/Berlin"

# A bound given as a year, a month or a day only: an end then means the end
# of that period.
_YEAR_ONLY = re.compile(r"^\d{4}$")
_MONTH_ONLY = re.compile(r"^\d{4}-\d{1,2}$")
_DAY_ONLY = re.compile(r"^\d{4}-\d{1,2}-\d{1,2}$")


def _bound(value: object, *, end: bool) -> pd.Timestamp:
    """
    This function reads a start or end into a UTC timestamp.

    A time without a zone is read as Europe/Berlin time, SMARD's own. An end
    given as a year, month or day only (``2026``, ``2026-11``,
    ``2026-11-30``, or a ``datetime.date``) covers that whole period.

    Args:
        value (object): A string, date, datetime or timestamp.
        end (bool): Whether this is the end of the range.

    Returns:
        pd.Timestamp: The bound in UTC (for an end, the last instant included).

    Raises:
        ValueError: If the value is not a date.
    """
    text = value.strip() if isinstance(value, str) else None
    whole: pd.DateOffset | None = None
    if isinstance(value, dt.date) and not isinstance(value, dt.datetime):
        whole = pd.DateOffset(days=1)
    elif text is not None and _YEAR_ONLY.match(text):
        whole, value = pd.DateOffset(years=1), f"{text}-01-01"
    elif text is not None and _MONTH_ONLY.match(text):
        whole, value = pd.DateOffset(months=1), f"{text}-01"
    elif text is not None and _DAY_ONLY.match(text):
        whole = pd.DateOffset(days=1)
    try:
        stamp = pd.Timestamp(cast("str", value))
    except (ValueError, TypeError) as exc:
        msg = f"Not a date: {value!r} (use for example 2026-11-30 or 2026-11-30T12:00)."
        raise ValueError(msg) from exc
    if pd.isna(stamp):
        msg = f"Not a date: {value!r}."
        raise ValueError(msg)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize(TIMEZONE, ambiguous=True, nonexistent="shift_forward")
    if end and whole is not None:
        stamp = stamp.tz_localize(None) + whole
        stamp = stamp.tz_localize(TIMEZONE, ambiguous=True, nonexistent="shift_forward")
        stamp -= pd.Timedelta(1, "ns")
    utc: pd.Timestamp = stamp.tz_convert("UTC")
    return utc


def _ms(stamp: pd.Timestamp) -> int:
    """
    This function turns a timestamp into SMARD's milliseconds since 1970 (UTC).

    Args:
        stamp (pd.Timestamp): A zone-aware timestamp.

    Returns:
        int: The milliseconds, rounded down.
    """
    return int(stamp.value // 1_000_000)


def _chunks_for(index: list[int], start: int | None, end: int | None) -> list[int]:
    """
    This function picks the chunks that cover a range.

    Chunk ``i`` covers ``[index[i], index[i + 1])``, the last one everything
    from its start on.

    Args:
        index (list[int]): Chunk starts in milliseconds, ascending.
        start (int | None): First millisecond wanted; ``None`` for the chunk
            holding ``end`` only (the last chunk when ``end`` is ``None`` too).
        end (int | None): Last millisecond wanted; ``None`` for no end.

    Returns:
        list[int]: The starts of the chunks to fetch, ascending.
    """
    if not index:
        return []
    if start is None:
        before = [t for t in index if end is None or t <= end]
        return before[-1:]
    picked = []
    for i, first in enumerate(index):
        nxt = index[i + 1] if i + 1 < len(index) else None
        if (end is None or first <= end) and (nxt is None or nxt > start):
            picked.append(first)
    return picked
