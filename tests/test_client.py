"""This module tests :mod:`pysmard.client`, on recorded and synthetic answers; the network is faked."""

from __future__ import annotations  # For postponed evaluation of annotations

import logging  # For the log levels captured
from pathlib import Path  # For the temporary output path

import pandas as pd  # For the expected timestamps
import pytest  # For fixtures, raises checks and approx
import requests  # For the connection errors raised
from wrapkit.http import RateLimitError  # For the rate-limit error
from wrapkit.testing import FakeResponse as WrapkitResponse  # For fake answers
from wrapkit.testing import FakeSession as WrapkitSession  # For wrapkit's fake session

from fakes import (
    HOUR_MS,  # For an hour in milliseconds
    PV_EARLIER,  # For the earlier photovoltaics chunk
    PV_LAST,  # For the last photovoltaics chunk
    TABLE_WEEK,  # For the recorded table week
    FakeResponse,  # For fake answers
    FakeSession,  # For the fake session
    hours,  # For hourly synthetic values
    load_fixture,  # For the recorded answers
    make_client,  # For the fake-backed client
    synthetic,  # For synthetic series routes
    table_routes,  # For the table routes
)
from pysmard import (
    SMARD,  # For the client under test
    SMARDError,  # For the error expected
    client,  # For the client module
    frames,  # For the frame columns
)


def test_repr_session_and_no_disk_state() -> None:
    """This function checks that the repr is short, a new session names the package, there is no cache."""
    client = SMARD()
    assert repr(client) == "SMARD(timeout=60.0)"
    assert "pysmard-client" in str(client.session.headers["User-Agent"])
    assert not hasattr(client, "cache_dir")
    assert repr(SMARD(timeout=5)) == "SMARD(timeout=5)"


def test_callers_session_keeps_its_user_agent() -> None:
    """This function checks that a caller's session with its own User-Agent keeps it (force_user_agent off)."""
    session = WrapkitSession(WrapkitResponse(json={"timestamps": [1]}))
    session.headers["User-Agent"] = "my-app/1.0"
    assert len(SMARD(session=session).index(4068)) == 1
    ((_, url, kwargs),) = session.calls
    assert url == f"{client.BASE_URL}chart_data/4068/DE/index_hour.json"
    assert "User-Agent" not in (kwargs.get("headers") or {})


def test_session_without_user_agent_gets_the_clients() -> None:
    """This function checks that a session with requests' own User-Agent sends the client's."""
    session = WrapkitSession(WrapkitResponse(json={"timestamps": [1]}))
    smard = SMARD(session=session)
    smard.index(4068)
    ((_, _, kwargs),) = session.calls
    assert kwargs["headers"]["User-Agent"] == smard.user_agent
    assert "pysmard-client/" in smard.user_agent


def test_only_the_answer_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    """This function checks that no request line is logged: wrapkit's DEBUG answer line names each request."""
    with caplog.at_level(logging.DEBUG, logger="pysmard"):
        make_client(FakeSession()).index(4068)
    messages = [r.getMessage() for r in caplog.records]
    assert len(messages) == 1
    assert messages[0].startswith("HTTP 200 for the index of filter 4068, DE, hour in ")


def test_own_session_is_closed() -> None:
    """This function checks that a session the client created is closed with it; a caller's is left open."""
    closed: list[bool] = []
    smard = SMARD()
    smard.session.close = lambda: closed.append(True)  # type: ignore[method-assign]
    with smard:
        pass
    assert closed == [True]
    session = WrapkitSession()
    with SMARD(session=session):
        pass
    assert not session.closed


# --------------------------------------------------------------------------- #
# Limits
# --------------------------------------------------------------------------- #
def test_rate_limit_constant() -> None:
    """This function checks that the limit is one request a second, with its source and no daily quota."""
    limit = client.SMARD_LIMIT
    assert limit.interval == pytest.approx(1.0)
    assert limit.per_day is None
    assert "no published limit" in limit.source
    assert "2026-12-05" in limit.source
    assert SMARD().limit is limit


def test_faster_rate_refused_slower_allowed() -> None:
    """This function checks that a rate above the limit raises; a slower one is accepted."""
    with pytest.raises(RateLimitError):
        SMARD(requests_per_second=2)
    SMARD(requests_per_second=0.5)


def test_requests_wait_on_one_throttle(sleeps: list[float]) -> None:
    """This function checks that every request waits on the shared throttle, across clients."""
    session = FakeSession()
    make_client(session).get_data(4068, start="2026-11-16", end="2026-11-16")
    make_client(session).get_data(4068, start="2026-11-16", end="2026-11-16")
    assert len(session.gets) == 4  # index + chunk, twice (one memo per client)
    assert len(sleeps) == 3
    assert all(0 < s <= 1.0 for s in sleeps)


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def test_get_data_recorded_week() -> None:
    """This function checks that a day of recorded photovoltaics comes from one chunk as typed long rows."""
    session = FakeSession()
    frame = make_client(session).get_data(
        "Photovoltaics", start="2026-11-16", end="2026-11-16"
    )
    assert session.gets == [
        "chart_data/4068/DE/index_hour.json",
        f"chart_data/4068/DE/4068_DE_hour_{PV_EARLIER}.json",
    ]
    assert list(frame.columns) == frames._COLUMNS
    assert len(frame) == 24
    assert str(frame["date"].dtype) == "datetime64[ns, UTC]"
    assert str(frame["date_local"].dtype) == "datetime64[ns, Europe/Berlin]"
    assert frame["date"].iloc[0] == pd.Timestamp(PV_EARLIER, unit="ms", tz="UTC")
    assert frame["date_local"].iloc[0] == pd.Timestamp(
        "2026-11-16 00:00", tz="Europe/Berlin"
    )
    assert set(frame["filter"]) == {4068}
    assert set(frame["filter_name"]) == {"Photovoltaics"}
    assert set(frame["unit"]) == {"MWh"}
    assert set(frame["region"]) == {"DE"}
    assert set(frame["resolution"]) == {"hour"}
    recorded = load_fixture(f"4068_DE_hour_{PV_EARLIER}.json")["series"]
    assert frame["value"].tolist() == [v for _, v in recorded]
    assert frame["value"].max() > 0


def test_index_is_memoised_per_client() -> None:
    """This function checks that the index is read once per client and listed as UTC timestamps."""
    session = FakeSession()
    client = make_client(session)
    stamps = client.index(4068)
    client.get_data(4068, start="2026-11-16", end="2026-11-16")
    assert session.gets.count("chart_data/4068/DE/index_hour.json") == 1
    assert stamps[-1] == pd.Timestamp(PV_LAST, unit="ms", tz="UTC")
    client.clear()
    client.index(4068)
    assert session.gets.count("chart_data/4068/DE/index_hour.json") == 2
    with pytest.raises(ValueError, match="one filter"):
        client.index("4068,410")


def test_default_range_is_latest_chunk_without_nulls() -> None:
    """This function checks that with no start the latest chunk is read and SMARD's trailing nulls are dropped."""
    session = FakeSession()
    client = make_client(session)
    frame = client.get_data(4068)
    assert session.gets[-1] == f"chart_data/4068/DE/4068_DE_hour_{PV_LAST}.json"
    recorded = load_fixture(f"4068_DE_hour_{PV_LAST}.json")["series"]
    assert len(frame) == sum(v is not None for _, v in recorded)
    full = client.get_data(4068, keep_missing=True)
    assert len(full) == len(recorded)
    assert full["value"].isna().sum() == sum(v is None for _, v in recorded)
    # An end alone picks the chunk holding it.
    before = client.get_data(4068, end="2026-11-16 05:00")
    assert before["date_local"].max() == pd.Timestamp(
        "2026-11-16 05:00", tz="Europe/Berlin"
    )
    assert len(before) == 6


def test_dst_day_has_25_hours() -> None:
    """This function checks that the day the clocks go back has 25 hours, two of them at 02:00 local."""
    frame = make_client(FakeSession()).get_data(
        410, start="2026-10-25", end="2026-10-25"
    )
    assert len(frame) == 25
    assert frame["date"].is_unique
    local = frame["date_local"].dt.strftime("%H:%M")
    assert (local == "02:00").sum() == 2
    assert set(frame["filter_name"]) == {"Total (grid load)"}


def test_daily_resolution() -> None:
    """This function checks that daily values come from a yearly chunk, dated at local midnight."""
    frame = make_client(FakeSession()).get_data(
        410, resolution="day", start="2026-01-01", end="2026-01-05"
    )
    assert len(frame) == 5
    assert frame["date_local"].iloc[0] == pd.Timestamp("2026-01-01", tz="Europe/Berlin")
    assert set(frame["resolution"]) == {"day"}


def test_range_across_chunks_and_filters() -> None:
    """This function checks that several filters and a range over two chunks are fetched, an unknown id without a name."""
    week = 7 * 24 * HOUR_MS
    t0 = 1_700_000_000_000
    routes = {
        **synthetic(
            4067, "AT", {t0: hours(t0, 1, 2, 3), t0 + week: hours(t0 + week, 4, 5)}
        ),
        **synthetic(999, "AT", {t0: hours(t0, 7.5), t0 + week: hours(t0 + week, 8.5)}),
    }
    session = FakeSession(routes)
    start = pd.Timestamp(t0 + HOUR_MS, unit="ms", tz="UTC")
    end = pd.Timestamp(t0 + week, unit="ms", tz="UTC")
    frame = make_client(session).get_data("4067,999", "at", start=start, end=end)
    assert frame[frame["filter"] == 4067]["value"].tolist() == [2, 3, 4]
    unknown = frame[frame["filter"] == 999]
    assert unknown["value"].tolist() == [8.5]
    assert unknown["filter_name"].isna().all()
    assert unknown["unit"].isna().all()
    with pytest.raises(ValueError, match="after end"):
        make_client(session).get_data(4067, "AT", start="2026-02-01", end="2026-01-01")


def test_tidy_and_polars() -> None:
    """This function checks that the tidy shape has UTC dates and that polars output works."""
    client = make_client(FakeSession())
    tidy = client.get_data(4068, start="2026-11-16", end="2026-11-16", tidy=True)
    assert list(tidy.columns) == [
        "date",
        "filter",
        "filter_name",
        "region",
        "resolution",
        "value",
        "unit",
    ]
    assert str(tidy["date"].dtype) == "datetime64[ns, UTC]"
    assert tidy["filter"].iloc[0] == "4068"
    frame = client.get_data(4068, start="2026-11-16", end="2026-11-16", as_polars=True)
    assert frame.height == 24
    empty = client.get_data(4068, start="2020-01-01", end="2020-01-02", tidy=True)
    assert empty.empty
    assert str(empty["date"].dtype) == "datetime64[ns, UTC]"


def test_prices_are_synthetic_and_flagged(caplog: pytest.LogCaptureFixture) -> None:
    """This function checks that price series carry EUR/MWh; the licensing note is logged once per client."""
    t0 = 1_700_000_000_000
    # Synthetic prices: made-up values, not SMARD data.
    session = FakeSession(synthetic(4169, "DE-LU", {t0: hours(t0, 12.5, -3.0, None)}))
    client = make_client(session)
    with caplog.at_level(logging.WARNING, logger="pysmard"):
        first = client.get_data("Price: Germany/Luxembourg", "DE-LU")
        client.get_data(4169, "DE-LU")
    assert first["value"].tolist() == [12.5, -3.0]
    assert set(first["unit"]) == {"EUR/MWh"}
    notes = [r for r in caplog.records if "datennutzung" in r.getMessage()]
    assert len(notes) == 1


def test_latest_falls_back_to_previous_chunk() -> None:
    """This function checks that latest falls back to the chunk before when one has no values yet."""
    week = 7 * 24 * HOUR_MS
    t0 = 1_700_000_000_000
    routes = synthetic(
        4067,
        "DE",
        {t0: hours(t0, 1, 2, 3, None), t0 + week: hours(t0 + week, None, None)},
    )
    client = make_client(FakeSession(routes))
    row = client.latest("Wind onshore")
    assert row["value"].tolist() == [3]
    assert row["date"].iloc[0] == pd.Timestamp(t0 + 2 * HOUR_MS, unit="ms", tz="UTC")
    recorded = make_client(FakeSession()).latest("4068", tidy=True)
    series = load_fixture(f"4068_DE_hour_{PV_LAST}.json")["series"]
    last = next(ms for ms, v in reversed(series) if v is not None)
    assert recorded["date"].iloc[0] == pd.Timestamp(last, unit="ms", tz="UTC")
    assert "date_local" not in recorded.columns
    single = synthetic(4067, "LU", {t0: hours(t0, None)})
    assert make_client(FakeSession(single)).latest(4067, "LU").empty


# --------------------------------------------------------------------------- #
# Errors and retries
# --------------------------------------------------------------------------- #
def test_404_means_no_data() -> None:
    """This function checks that SMARD's 404 for a combination it does not serve is an error."""
    with pytest.raises(
        SMARDError, match="no data for the index of filter 4068, AT, week"
    ):
        make_client(FakeSession()).get_data(4068, "AT", "week")


@pytest.mark.parametrize(
    ("reply", "match"),
    [
        (FakeResponse(400, "bad"), "HTTP 400"),
        (FakeResponse(200, "<html>"), "not JSON"),
        (FakeResponse(200, [1, 2]), "unexpected answer"),
        (FakeResponse(200, {"stamps": []}), "no timestamps list"),
    ],
)
def test_bad_index_answers(reply: FakeResponse, match: str) -> None:
    """This function checks that errors and answers of the wrong shape raise SMARDError."""
    session = FakeSession({"chart_data/4068/DE/index_hour.json": reply})
    with pytest.raises(SMARDError, match=match):
        make_client(session).index(4068)


def test_chunk_without_series() -> None:
    """This function checks that a chunk without a series list raises SMARDError."""
    routes = synthetic(4068, "DE", {5: []})
    routes["chart_data/4068/DE/4068_DE_hour_5.json"] = FakeResponse(
        200, {"meta_data": {}}
    )
    with pytest.raises(SMARDError, match="no series list"):
        make_client(FakeSession(routes)).get_data(4068)


def test_connection_error_keeps_its_type(sleeps: list[float]) -> None:
    """This function checks that a connection that keeps dropping is raised as the requests error."""
    path = "chart_data/4068/DE/index_hour.json"
    session = FakeSession({path: [requests.ConnectionError("reset")] * 4})
    with pytest.raises(requests.ConnectionError, match="reset"):
        make_client(session).index(4068)
    assert session.gets.count(path) == 4
    assert sleeps == [1.0, 2.0, 4.0]


def test_server_errors_are_retried(sleeps: list[float]) -> None:
    """This function checks that a 503 and a dropped connection are retried, then the answer is used."""
    path = "chart_data/4068/DE/index_hour.json"
    good = FakeResponse(200, {"timestamps": [1, 2]})
    session = FakeSession(
        {
            path: [
                FakeResponse(503, "busy", {"Retry-After": "2"}),
                requests.ConnectionError("reset"),
                good,
            ]
        }
    )
    assert len(make_client(session).index(4068)) == 2
    assert session.gets.count(path) == 3
    assert 2.0 in sleeps


# --------------------------------------------------------------------------- #
# Table data
# --------------------------------------------------------------------------- #
def test_table_data() -> None:
    """This function checks that the recorded table chunk is chosen by start, by date or as the latest."""
    session = FakeSession(table_routes())
    client = make_client(session)
    frame = client.table_data("Wind offshore")
    values = load_fixture(f"table_1225_DE_quarterhour_{TABLE_WEEK}.json")["series"][0][
        "values"
    ]
    assert frame["value"].tolist() == [v["versions"][0]["value"] for v in values]
    assert list(frame.columns) == [*frames._COLUMNS, "version"]
    assert set(frame["resolution"]) == {"quarterhour"}
    assert frame["version"].isna().all()
    assert client.table_data(1225, timestamp=TABLE_WEEK).equals(frame)
    assert client.table_data(1225, timestamp="2022-03-23").equals(frame)
    assert client.table_data(1225, timestamp="2000-01-01").empty
    with pytest.raises(ValueError, match="one filter"):
        client.table_data("1225,410")


def test_table_data_versions_and_bad_answers() -> None:
    """This function checks that several versions give several rows; a missing series list raises."""
    path = f"table_data/1225/DE/1225_DE_quarterhour_{TABLE_WEEK}.json"
    versions = {
        "series": [
            {
                "values": [
                    {
                        "timestamp": TABLE_WEEK,
                        "versions": [
                            {"value": 1, "name": "a"},
                            {"value": 2, "name": "b"},
                        ],
                    }
                ]
            }
        ]
    }
    client = make_client(
        FakeSession({**table_routes(), path: FakeResponse(200, versions)})
    )
    frame = client.table_data(1225)
    assert frame["version"].tolist() == ["a", "b"]
    empty = make_client(
        FakeSession({**table_routes(), path: FakeResponse(200, {"series": []})})
    )
    assert empty.table_data(1225).empty
    broken = make_client(
        FakeSession({**table_routes(), path: FakeResponse(200, {"rows": []})})
    )
    with pytest.raises(SMARDError, match="no series list"):
        broken.table_data(1225)


# --------------------------------------------------------------------------- #
# Files and incremental updates
# --------------------------------------------------------------------------- #
def test_writers(tmp_path: Path) -> None:
    """This function checks that CSV, Excel, Parquet and JSON are written."""
    client = make_client(FakeSession())
    args = {"start": "2026-11-16", "end": "2026-11-16"}
    for name, method in (
        ("a.csv", client.to_csv),
        ("a.xlsx", client.to_excel),
        ("a.parquet", client.to_parquet),
        ("a.json", client.to_json),
    ):
        written = method(tmp_path / name, 4068, **args)
        assert written.exists()
    assert len(pd.read_csv(tmp_path / "a.csv")) == 24
    assert len(pd.read_parquet(tmp_path / "a.parquet")) == 24
