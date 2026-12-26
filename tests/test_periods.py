"""This module tests :mod:`pysmard.periods`."""

from __future__ import annotations  # For postponed evaluation of annotations

import datetime as dt  # For a date-only bound

import numpy as np  # For numpy's numbers and dates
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


@pytest.mark.parametrize(
    ("spelling", "iso"),
    [
        ("20261130", "2026-11-30"),
        ("2026/11/30", "2026-11-30"),
        ("2026/11", "2026-11"),
        (20261130, "2026-11-30"),
        (2026, "2026"),
        (np.int64(2026), "2026"),
        (np.datetime64("2026-11-30"), "2026-11-30"),
        (pd.Period("2026-11", "M"), "2026-11"),
    ],
)
@pytest.mark.parametrize("end", [False, True])
def test_other_spellings_of_a_period(spelling: object, iso: str, *, end: bool) -> None:
    """This function checks that another spelling of a day, month or year covers the same whole period."""
    assert periods._bound(spelling, end=end) == periods._bound(iso, end=end)


@pytest.mark.parametrize(
    "text", ["20261130T1200", "2026/11/30 12:00", "2026-11-30 12:00", "2026-11-30T12"]
)
def test_times_are_instants(text: str) -> None:
    """This function checks that a bound with a time is that instant, in Berlin time."""
    noon = pd.Timestamp("2026-11-30 11:00", tz="UTC")
    assert periods._bound(text, end=True) == noon


@pytest.mark.parametrize(
    "value",
    [
        "01.11.2026",
        "30.11.2026",
        "01/11/2026",
        "2026.11.30",
        "1 June 2026",
        "2026-Q2",
        "2026-W48",
        "202611",
        "2026-13-01",
        "2026-11-30/2026-12-02",
        "today",
        2026.0,
        2026.11,
        1_795_993_200_000,
        True,
        pd.NaT,
    ],
)
@pytest.mark.parametrize("end", [False, True])
def test_unclear_dates_are_refused(value: object, *, end: bool) -> None:
    """This function checks that a date that can be misread raises, naming the spelling to use."""
    with pytest.raises(ValueError, match=r"Not a date.*2026-11-30"):
        periods._bound(value, end=end)
