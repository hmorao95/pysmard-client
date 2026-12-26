"""This module tests :mod:`pysmard.incremental` and the CSV updates of :class:`pysmard.SMARD`; the network is faked."""

from __future__ import annotations  # For postponed evaluation of annotations

import logging  # For the level of the captured log
from collections import Counter  # For counting the stored values
from pathlib import Path  # For the temporary CSV paths
from typing import Any  # For the option types

import pandas as pd  # For timestamps and reading back the CSV
import pytest  # For parametrisation and raises checks
from wrapkit.incremental import SchemaChangeError  # For the shape-change error

from fakes import (
    FakeSession,  # For the fake session
    Reply,  # For the route type
    hours,  # For hourly values
    make_client,  # For the fake-backed client
    synthetic,  # For synthetic series routes
)
from pysmard import incremental  # For the stored-dates helper


def _three(t0: int, *values: float) -> dict[str, Reply]:
    """This function builds the routes for a synthetic wind series with one chunk."""
    return synthetic(4067, "DE", {t0: hours(t0, *values)})


@pytest.mark.parametrize("tidy", [False, True])
def test_update_csv(tmp_path: Path, *, tidy: bool) -> None:
    """This function checks that update_csv creates the CSV, then adds new rows and revisions, then reports it up to date."""
    t0 = 1_700_000_000_000
    path = tmp_path / "wind.csv"
    start = pd.Timestamp(t0, unit="ms", tz="UTC")
    created = make_client(FakeSession(_three(t0, 1, 2))).update_csv(
        path, 4067, start=start, tidy=tidy
    )
    assert len(created) == 2
    client = make_client(FakeSession(_three(t0, 1, 2.5, 3)))
    delta = client.update_csv(path, 4067, tidy=tidy)
    assert delta["value"].tolist() == [2.5, 3]
    stored = pd.read_csv(path)
    assert stored["value"].tolist() == [1, 2.5, 3]
    assert pd.to_datetime(stored["date"], utc=True).is_monotonic_increasing
    assert client.update_csv(path, 4067, tidy=tidy).empty
    fresh = make_client(FakeSession(_three(t0, 1, 2.5, 3, 4)))
    new = fresh.new_observations(path, 4067, start=start, tidy=tidy)
    assert new["value"].tolist() == [4]


def test_update_csv_edges(tmp_path: Path) -> None:
    """This function checks that nothing fetched writes nothing; a foreign CSV is refused."""
    path = tmp_path / "none.csv"
    empty = make_client(FakeSession(synthetic(4067, "DE", {5: []})))
    assert empty.update_csv(path, 4067).empty
    assert not path.exists()
    foreign = tmp_path / "foreign.csv"
    foreign.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SMARD extract"):
        empty.update_csv(foreign, 4067)
    blank = tmp_path / "blank.csv"
    blank.write_text("filter,date\n,\n", encoding="utf-8")
    assert incremental._spans(blank).empty


def test_update_csv_refuses_another_shape(tmp_path: Path) -> None:
    """This function checks that switching to the tidy shape raises, and an empty fetch leaves the file."""
    t0 = 1_700_000_000_000
    path = tmp_path / "wind.csv"
    start = pd.Timestamp(t0, unit="ms", tz="UTC")
    client = make_client(FakeSession(_three(t0, 1, 2)))
    client.update_csv(path, 4067, start=start)
    written = path.read_bytes()
    with pytest.raises(SchemaChangeError):
        client.update_csv(path, 4067, start=start, tidy=True)
    assert path.read_bytes() == written
    # Nothing fetched leaves a stored file as it is.
    empty = make_client(FakeSession(synthetic(4067, "DE", {5: []})))
    assert empty.update_csv(path, 4067).empty
    assert path.read_bytes() == written


def test_new_observations_against_frame() -> None:
    """This function checks that, against a frame, unchanged rows are left out."""
    t0 = 1_700_000_000_000
    client = make_client(FakeSession(_three(t0, 1, 2)))
    prior = client.get_data(4067)
    assert client.new_observations(prior, 4067).empty
    assert len(client.new_observations(prior.iloc[:1], 4067)) == 1


# --------------------------------------------------------------------------- #
# Where an update resumes
# --------------------------------------------------------------------------- #
_YEAR = pd.date_range("2025-01-01", "2025-12-31", tz="Europe/Berlin")


def _ms(stamp: pd.Timestamp) -> int:
    """This function turns a timestamp into SMARD's milliseconds."""
    return stamp.value // 1_000_000


def _padded(days: int) -> dict[str, Reply]:
    """This function builds a daily series with values for the first days of 2025 and null to 31 December, as SMARD pads it."""
    series = [[_ms(d), i + 1.0 if i < days else None] for i, d in enumerate(_YEAR)]
    return synthetic(1223, "DE", {_ms(_YEAR[0]): series}, "day")


def _weeks(
    fid: int, region: str = "DE", resolution: str = "hour", weeks: int = 6
) -> dict[str, Reply]:
    """This function builds a series of weekly chunks from Monday 6 October 2025, with one value a day."""
    first = pd.Timestamp("2025-10-06", tz="Europe/Berlin")
    chunks = {}
    for week in range(weeks):
        days = [first + pd.DateOffset(days=7 * week + d) for d in range(7)]
        chunks[_ms(days[0])] = [[_ms(d), float(fid + d.day)] for d in days]
    return synthetic(fid, region, chunks, resolution)


def _held(path: Path) -> dict[tuple[int, str, str], int]:
    """This function counts the stored values of each series of a CSV."""
    stored = pd.read_csv(path).dropna(subset=["value"])
    keys = zip(stored["filter"], stored["region"], stored["resolution"], strict=True)
    return dict(Counter(keys))


@pytest.mark.parametrize("tidy", [False, True])
def test_update_fills_days_stored_without_a_value(
    tmp_path: Path, *, tidy: bool
) -> None:
    """This function checks that days kept without a value are asked for again until they have one."""
    path = tmp_path / "lignite.csv"

    def run(days: int, **start: Any) -> int:
        client = make_client(FakeSession(_padded(days)))
        client.update_csv(
            path, 1223, resolution="day", keep_missing=True, tidy=tidy, **start
        )
        stored = pd.read_csv(path)
        assert len(stored) == len(_YEAR)
        return int(stored["value"].count())

    assert run(61, start="2025") == 61
    assert [run(days) for days in (68, 180, 365)] == [68, 180, 365]


def test_update_of_a_series_without_any_value(tmp_path: Path) -> None:
    """This function checks that a series stored before its first value is filled from the file's first day."""
    path = tmp_path / "generation.csv"
    options: dict[str, Any] = {"resolution": "day", "keep_missing": True}

    def run(lignite: int, **start: Any) -> int:
        coal = {k.replace("1223", "4069"): v for k, v in _padded(60).items()}
        client = make_client(FakeSession({**_padded(lignite), **coal}))
        return len(client.update_csv(path, "4069,1223", **options, **start))

    assert run(0, start="2025") == 2 * len(_YEAR)
    assert run(40) == 40
    assert _held(path) == {(1223, "DE", "day"): 40, (4069, "DE", "day"): 60}


def test_update_of_a_file_without_any_value(tmp_path: Path) -> None:
    """This function checks that a file begun before the first value is filled from its first day."""
    path = tmp_path / "lignite.csv"
    options: dict[str, Any] = {"resolution": "day", "keep_missing": True}
    empty = make_client(FakeSession(_padded(0)))
    assert len(empty.update_csv(path, 1223, start="2025", **options)) == len(_YEAR)
    later = make_client(FakeSession(_padded(40)))
    assert len(later.update_csv(path, 1223, **options)) == 40
    assert _held(path) == {(1223, "DE", "day"): 40}


def test_lookback_counts_from_today_for_a_forecast(tmp_path: Path) -> None:
    """This function checks that a file that runs ahead of today still gets the revisions of the last days."""
    path = tmp_path / "forecast.csv"
    now = pd.Timestamp.now("UTC").floor("h")
    t0 = _ms(now - pd.Timedelta(days=5))
    ahead = [float(i) for i in range(24 * 10)]  # five days back, five ahead
    first = make_client(FakeSession(synthetic(411, "DE", {t0: hours(t0, *ahead)})))
    first.update_csv(path, 411, start=now - pd.Timedelta(days=5))
    revised = 24 * 4  # yesterday
    ahead[revised] = -1.0
    second = make_client(FakeSession(synthetic(411, "DE", {t0: hours(t0, *ahead)})))
    assert second.update_csv(path, 411, lookback_days=2)["value"].tolist() == [-1.0]


@pytest.mark.parametrize("start", [None, "2025-11-13"])
def test_a_short_file_keeps_its_first_date(tmp_path: Path, start: str | None) -> None:
    """This function checks that the look-back adds no rows from before the first run's range."""
    path = tmp_path / "pv.csv"
    session = FakeSession(_weeks(4068))
    created = make_client(session).update_csv(path, 4068, start=start)
    assert len(created) == (7 if start is None else 4)  # the last week, or part of it
    assert make_client(session).update_csv(path, 4068).empty
    assert len(pd.read_csv(path)) == len(created)
    # An earlier start still adds the rows before.
    assert len(make_client(session).update_csv(path, 4068, start="2025-10-06")) > 0
    assert _held(path) == {(4068, "DE", "hour"): 42}


@pytest.mark.parametrize("tidy", [False, True])
@pytest.mark.parametrize(
    ("filter_", "options", "key"),
    [
        ("4068,4067", {}, (4067, "DE", "hour")),
        ("4068", {"region": "AT"}, (4068, "AT", "hour")),
        ("4068", {"resolution": "quarterhour"}, (4068, "DE", "quarterhour")),
    ],
)
def test_added_series_starts_where_the_file_does(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    filter_: str,
    options: dict[str, Any],
    key: tuple[int, str, str],
    *,
    tidy: bool,
) -> None:
    """This function checks that a filter, region or resolution new to the file is fetched from the file's first date."""
    path = tmp_path / "generation.csv"
    session = FakeSession(
        {
            **_weeks(4068),
            **_weeks(4067),
            **_weeks(4068, region="AT"),
            **_weeks(4068, resolution="quarterhour"),
        }
    )
    old = (4068, "DE", "hour")
    make_client(session).update_csv(path, "4068", start="2025-10-08", tidy=tidy)
    assert _held(path) == {old: 40}
    session.gets.clear()
    with caplog.at_level(logging.INFO, logger="pysmard"):
        added = make_client(session).update_csv(path, filter_, tidy=tidy, **options)
    assert len(added) == 40
    assert _held(path) == {old: 40, key: 40}
    named = f"{path} holds no values of filter {key[0]}, {key[1]}, {key[2]} yet"
    assert named in caplog.text
    # The series already stored is asked for its last two weeks only.
    again = [p for p in session.gets if "4068_DE_hour_" in p]
    assert len(again) == (2 if options == {} else 0)
    assert make_client(session).update_csv(path, filter_, tidy=tidy, **options).empty


def test_update_returns_rows_sorted_by_filter(tmp_path: Path) -> None:
    """This function checks that an update returns its rows in the order of get_data, whatever the order asked for."""
    path = tmp_path / "generation.csv"
    session = FakeSession({**_weeks(4068), **_weeks(4067), **_weeks(1223)})
    make_client(session).update_csv(path, "4068", start="2025-10-08")
    added = make_client(session).update_csv(path, "4068,4067,1223")
    assert added["filter"].drop_duplicates().tolist() == [1223, 4067]


# --------------------------------------------------------------------------- #
# Files that hold the forecast under the name "Netzlast"
# --------------------------------------------------------------------------- #
@pytest.fixture
def load_session() -> FakeSession:
    """This function serves the measured and the forecast grid load of Germany and Austria."""
    return FakeSession(
        {
            **_weeks(410),
            **_weeks(411),
            **_weeks(410, region="AT"),
            **_weeks(411, region="AT"),
        }
    )


@pytest.mark.parametrize("tidy", [False, True])
@pytest.mark.parametrize("name", ["Netzlast", 410, "Total (grid load)"])
@pytest.mark.parametrize(
    "options", [{}, {"start": "2025-10-08"}, {"region": "AT"}], ids=str
)
def test_forecast_file_is_not_continued_as_load(
    tmp_path: Path,
    load_session: FakeSession,
    name: object,
    options: dict[str, Any],
    *,
    tidy: bool,
) -> None:
    """This function checks that measured load is not added to a file that holds the forecast in its place."""
    path = tmp_path / "load.csv"
    client = make_client(load_session)
    client.update_csv(path, 411, start="2025-10-08", tidy=tidy)
    before = path.read_bytes()
    load_session.gets.clear()
    with pytest.raises(ValueError, match=r"forecast.*'Netzlast'.*[Dd]elete") as info:
        client.update_csv(path, name, tidy=tidy, **options)
    assert str(path) in str(info.value)
    assert path.read_bytes() == before
    assert load_session.gets == []
    prior = pd.read_csv(path)
    for existing in (path, prior):
        with pytest.raises(ValueError, match="forecast"):
            client.new_observations(existing, name, tidy=tidy, **options)


def test_forecast_file_can_go_on(tmp_path: Path, load_session: FakeSession) -> None:
    """This function checks that the forecast, or both series together, can still be updated."""
    path = tmp_path / "load.csv"
    client = make_client(load_session)
    client.update_csv(path, 411, start="2025-10-08")
    assert client.update_csv(path, "Forecast grid load").empty
    assert len(client.update_csv(path, "410,411")) == 40
    assert _held(path) == {(410, "DE", "hour"): 40, (411, "DE", "hour"): 40}
    # In a file that holds both, either can go on alone.
    assert client.update_csv(path, "Netzlast").empty
    assert len(client.update_csv(path, "Netzlast", region="AT")) == 40


def test_load_file_can_take_the_forecast(
    tmp_path: Path, load_session: FakeSession
) -> None:
    """This function checks that a file of measured load takes the forecast as an added series."""
    path = tmp_path / "load.csv"
    client = make_client(load_session)
    client.update_csv(path, "Netzlast", start="2025-10-08")
    assert _held(path) == {(410, "DE", "hour"): 40}
    assert len(client.update_csv(path, 411)) == 40
