"""This module tests :mod:`pysmard.periods`."""

from __future__ import annotations  # For postponed evaluation of annotations

import datetime as dt  # For a date-only bound

import pandas as pd  # For the expected timestamps
import pytest  # For raises checks

from pysmard import periods  # For the helpers under test


def test_bounds() -> None:
    """This function checks that naive times are Berlin time and date-only ends cover the whole period."""
    utc = "UTC"
    assert periods._bound("2026-11-30", end=False) == pd.Timestamp(
        "2026-11-29 23:00", tz=utc
    )
    assert periods._bound("2026-11-30", end=True) == pd.Timestamp(
        "2026-11-30 23:00", tz=utc
    ) - pd.Timedelta(1, "ns")
    assert periods._bound(dt.date(2026, 7, 1), end=True) == pd.Timestamp(
        "2026-07-01 22:00", tz=utc
    ) - pd.Timedelta(1, "ns")
    assert periods._bound("2026-11", end=True) == pd.Timestamp(
        "2026-11-30 23:00", tz=utc
    ) - pd.Timedelta(1, "ns")
    assert periods._bound("2026", end=True) == pd.Timestamp(
        "2026-12-31 23:00", tz=utc
    ) - pd.Timedelta(1, "ns")
    assert periods._bound("2026", end=False) == pd.Timestamp("2025-12-31 23:00", tz=utc)
    assert periods._bound("2026-11-30T12:00Z", end=True) == pd.Timestamp(
        "2026-11-30 12:00", tz=utc
    )
    stamp = pd.Timestamp("2026-11-30 12:00", tz="Europe/Lisbon")
    assert periods._bound(stamp, end=False) == pd.Timestamp("2026-11-30 12:00", tz=utc)
    for bad in ("", "soon", None):
        with pytest.raises(ValueError, match="Not a date"):
            periods._bound(bad, end=False)


def test_chunks_for() -> None:
    """This function checks that only the chunks that overlap the range are picked."""
    index = [0, 10, 20, 30]
    assert periods._chunks_for(index, 12, 25) == [10, 20]
    assert periods._chunks_for(index, 10, 19) == [10]
    assert periods._chunks_for(index, 35, None) == [30]
    assert periods._chunks_for(index, None, None) == [30]
    assert periods._chunks_for(index, None, 15) == [10]
    assert periods._chunks_for(index, -5, -1) == []
    assert periods._chunks_for(index, None, -1) == []
    assert periods._chunks_for([], 0, 1) == []
