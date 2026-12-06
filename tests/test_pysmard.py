"""
Tests for :mod:`pysmard`, on recorded and synthetic SMARD answers.

No test calls the network: a fake session answers from ``tests/fixtures``
(see its ``NOTICE.md``) or from routes a test sets up. Price answers are
always synthetic. The one live smoke test is marked ``live`` and runs only
with ``pytest -m live``.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import sys
from pathlib import Path
from typing import Any, cast

import fire
import pandas as pd
import pytest
import requests
from wrapkit.http import RateLimitError

import pysmard
from pysmard import core
from pysmard.core import SMARD, SMARDError

FIXTURES = Path(__file__).parent / "fixtures"

# Chunk starts of the recorded fixtures (milliseconds, UTC).
PV_LAST = 1795993200000  # Monday 2026-11-30 00:00 Berlin
PV_EARLIER = 1794783600000  # Monday 2026-11-16 00:00 Berlin
LOAD_DST = 1792360800000  # Monday 2026-10-19 00:00 Berlin (week of the DST end)
LOAD_2026 = 1767222000000  # 2026-01-01 00:00 Berlin (daily chunk)
TABLE_WEEK = 1647817200000  # Monday 2022-03-21 00:00 Berlin
HOUR_MS = 3_600_000


def _fixture(name: str) -> dict[str, Any]:
    """Read a fixture answer."""
    payload: dict[str, Any] = json.loads((FIXTURES / name).read_text("utf-8"))
    return payload


class _Resp:
    """A minimal stand-in for :class:`requests.Response`."""

    def __init__(
        self, status: int, payload: object, headers: dict[str, str] | None = None
    ) -> None:
        """Store the status, body and headers."""
        self.status_code = status
        self.payload = payload
        self.headers = headers or {}
        self.text = payload if isinstance(payload, str) else json.dumps(payload)

    def json(self) -> Any:
        """Decode the body."""
        if isinstance(self.payload, str):
            return json.loads(self.payload)
        return self.payload


Reply = _Resp | Exception | list[Any]


def _fixture_name(path: str) -> str:
    """Map a SMARD path to the fixture file that records it."""
    kind, fid, region, name = path.split("/")
    if name.startswith("index_"):
        return f"index_{fid}_{region}_{name[len('index_') :]}"
    return f"table_{name}" if kind == "table_data" else name


class _FakeSession:
    """Answers GETs from routes, then the fixtures, else 404; records calls."""

    def __init__(self, routes: dict[str, Reply] | None = None) -> None:
        """Keep the routes (paths below BASE_URL)."""
        self.routes = dict(routes or {})
        self.gets: list[str] = []
        self.headers: dict[str, str] = {}

    def get(self, url: str, **_kwargs: Any) -> _Resp:
        """Answer a GET."""
        assert url.startswith(core.BASE_URL)
        path = url[len(core.BASE_URL) :]
        self.gets.append(path)
        reply = self.routes.get(path)
        if isinstance(reply, list):  # a queue of answers
            reply = reply.pop(0)
        if reply is None:
            file = FIXTURES / _fixture_name(path)
            reply = (
                _Resp(200, _fixture(file.name))
                if file.exists()
                else _Resp(404, "<html>Not found</html>")
            )
        if isinstance(reply, Exception):
            raise reply
        return reply


def _client(session: _FakeSession, **kwargs: Any) -> SMARD:
    """A client on a fake session."""
    return SMARD(session=cast("requests.Session", session), **kwargs)


def _synthetic(
    fid: int, region: str, chunks: dict[int, list[list[Any]]], resolution: str = "hour"
) -> dict[str, Reply]:
    """Routes for a synthetic series: an index and one answer per chunk."""
    routes: dict[str, Reply] = {
        f"chart_data/{fid}/{region}/index_{resolution}.json": _Resp(
            200, {"timestamps": sorted(chunks)}
        )
    }
    for start, series in chunks.items():
        path = f"chart_data/{fid}/{region}/{fid}_{region}_{resolution}_{start}.json"
        routes[path] = _Resp(200, {"meta_data": {"version": 1}, "series": series})
    return routes


def _hours(start: int, *values: float | None) -> list[list[Any]]:
    """Hourly ``[ms, value]`` pairs from ``start``."""
    return [[start + i * HOUR_MS, v] for i, v in enumerate(values)]


# --------------------------------------------------------------------------- #
# Package surface
# --------------------------------------------------------------------------- #
def test_exports() -> None:
    """The package re-exports the public names."""
    assert pysmard.SMARD is SMARD
    assert set(pysmard.__all__) == set(core.__all__)


def test_version_matches_citation() -> None:
    """The version in pyproject.toml, CITATION.cff and the README agree."""
    root = Path(__file__).parents[1]
    pyproject = (root / "pyproject.toml").read_text("utf-8")
    citation = (root / "CITATION.cff").read_text("utf-8")
    readme = (root / "README.md").read_text("utf-8")
    version = pyproject.split('version = "', 1)[1].split('"', 1)[0]
    assert f'version: "{version}"' in citation
    assert f"(v{version})" in readme


def test_repr_session_and_no_disk_state() -> None:
    """The repr is short, a new session names the package, there is no cache."""
    client = SMARD()
    assert repr(client) == "SMARD(timeout=60.0)"
    assert "pysmard-client" in str(client.session.headers["User-Agent"])
    assert not hasattr(client, "cache_dir")


# --------------------------------------------------------------------------- #
# Limits
# --------------------------------------------------------------------------- #
def test_rate_limit_constant() -> None:
    """One request a second, with its source; no daily quota."""
    limit = core.SMARD_LIMIT
    assert limit.interval == pytest.approx(1.0)
    assert limit.per_day is None
    assert "no published limit" in limit.source
    assert "2026-12-05" in limit.source
    assert SMARD().limit is limit


def test_faster_rate_refused_slower_allowed() -> None:
    """A rate above the limit raises; a slower one is accepted."""
    with pytest.raises(RateLimitError):
        SMARD(requests_per_second=2)
    SMARD(requests_per_second=0.5)


def test_requests_wait_on_one_throttle(sleeps: list[float]) -> None:
    """Every request waits on the shared throttle, across clients."""
    session = _FakeSession()
    _client(session).get_data(4068, start="2026-11-16", end="2026-11-16")
    _client(session).get_data(4068, start="2026-11-16", end="2026-11-16")
    assert len(session.gets) == 4  # index + chunk, twice (one memo per client)
    assert len(sleeps) == 3
    assert all(0 < s <= 1.0 for s in sleeps)


# --------------------------------------------------------------------------- #
# Filters
# --------------------------------------------------------------------------- #
def test_filter_table_checked_against_spec() -> None:
    """The spec's disagreements are resolved as documented."""
    assert core.FILTERS[125].name == "Forecast generation: photovoltaics"
    assert 126 not in core.FILTERS
    assert core.FILTERS[257].name_de == "Marktpreis: Polen"
    assert core.FILTERS[258].name_de == "Marktpreis: Schweden 4"
    assert core.FILTERS[411].category == "consumption_forecast"
    assert {f.unit for f in core.FILTERS.values() if f.is_price} == {"EUR/MWh"}
    assert {f.unit for f in core.FILTERS.values() if not f.is_price} == {"MWh"}
    assert len(core.FILTERS) == 38


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (4068, 4068),
        ("4068", 4068),
        (" 410 ", 410),
        ("Photovoltaics", 4068),
        ("stromerzeugung: photovoltaik", 4068),
        ("wind onshore", 4067),
        ("Österreich", 4170),
        ("osterreich", 4170),
        ("Grosshandel", None),
        ("Schweden", 258),
        ("Residuallast", 4359),
        (999, 999),
    ],
)
def test_filter_id(name: object, expected: int | None) -> None:
    """Ids pass through; names match exactly, or as the only match."""
    if expected is None:
        with pytest.raises(ValueError, match="No SMARD filter"):
            core.filter_id(name)
    else:
        assert core.filter_id(name) == expected
        assert SMARD.filter_id(name) == expected


def test_filter_id_ambiguous_and_bool() -> None:
    """A name shared by several filters, and booleans, are refused."""
    with pytest.raises(ValueError, match="several SMARD filters"):
        core.filter_id("Photovoltaik")
    with pytest.raises(ValueError, match="No SMARD filter"):
        core.filter_id(True)  # ruff: ignore[boolean-positional-value-in-call] - the value under test


def test_find_filters_and_table() -> None:
    """Lookups by text and category; the table as a frame."""
    wind = core.find_filters("wind")
    assert [f.id for f in wind] == [1225, 4067, 3791, 123, 5097]
    assert [f.id for f in core.find_filters("wind", "generation")] == [1225, 4067]
    assert core.find_filters("4169")[0].id == 4169
    with pytest.raises(ValueError, match="Unknown category"):
        core.find_filters("", "imports")
    table = SMARD.filters("price")
    assert list(table.columns) == ["filter", "name", "name_de", "category", "unit"]
    assert len(table) == 16
    assert str(table["filter"].dtype) == "Int64"
    assert len(core.filters()) == len(core.FILTERS)
    assert core.filters(query="nothing like this").empty


def test_filter_ids_parsing() -> None:
    """Filters come as one, a list or a separated string; duplicates dropped."""
    assert core._filter_ids("4068, Wind onshore;4068") == [4068, 4067]
    assert core._filter_ids([410, "4359"]) == [410, 4359]
    assert core._filter_ids(4068) == [4068]
    with pytest.raises(ValueError, match="No SMARD filter given"):
        core._filter_ids(" , ")
    with pytest.raises(ValueError, match="positive"):
        core._filter_ids(-1)


# --------------------------------------------------------------------------- #
# Arguments
# --------------------------------------------------------------------------- #
def test_region_and_resolution() -> None:
    """Codes are checked and spelled as SMARD spells them."""
    assert core._region("de-lu") == "DE-LU"
    assert core._region("tennet") == "TenneT"
    with pytest.raises(ValueError, match="Unknown SMARD region"):
        core._region("FR")
    assert core._resolution("Quarter-Hour") == "quarterhour"
    assert core._resolution("15min") == "quarterhour"
    assert core._resolution("daily") == "day"
    with pytest.raises(ValueError, match="Unknown SMARD resolution"):
        core._resolution("minute")


def test_bounds() -> None:
    """Naive times are Berlin time; date-only ends cover the whole period."""
    utc = "UTC"
    assert core._bound("2026-11-30", end=False) == pd.Timestamp(
        "2026-11-29 23:00", tz=utc
    )
    assert core._bound("2026-11-30", end=True) == pd.Timestamp(
        "2026-11-30 23:00", tz=utc
    ) - pd.Timedelta(1, "ns")
    assert core._bound(dt.date(2026, 7, 1), end=True) == pd.Timestamp(
        "2026-07-01 22:00", tz=utc
    ) - pd.Timedelta(1, "ns")
    assert core._bound("2026-11", end=True) == pd.Timestamp(
        "2026-11-30 23:00", tz=utc
    ) - pd.Timedelta(1, "ns")
    assert core._bound("2026", end=True) == pd.Timestamp(
        "2026-12-31 23:00", tz=utc
    ) - pd.Timedelta(1, "ns")
    assert core._bound("2026", end=False) == pd.Timestamp("2025-12-31 23:00", tz=utc)
    assert core._bound("2026-11-30T12:00Z", end=True) == pd.Timestamp(
        "2026-11-30 12:00", tz=utc
    )
    stamp = pd.Timestamp("2026-11-30 12:00", tz="Europe/Lisbon")
    assert core._bound(stamp, end=False) == pd.Timestamp("2026-11-30 12:00", tz=utc)
    for bad in ("", "soon", None):
        with pytest.raises(ValueError, match="Not a date"):
            core._bound(bad, end=False)


def test_chunks_for() -> None:
    """Only the chunks that overlap the range are picked."""
    index = [0, 10, 20, 30]
    assert core._chunks_for(index, 12, 25) == [10, 20]
    assert core._chunks_for(index, 10, 19) == [10]
    assert core._chunks_for(index, 35, None) == [30]
    assert core._chunks_for(index, None, None) == [30]
    assert core._chunks_for(index, None, 15) == [10]
    assert core._chunks_for(index, -5, -1) == []
    assert core._chunks_for(index, None, -1) == []
    assert core._chunks_for([], 0, 1) == []


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def test_get_data_recorded_week() -> None:
    """A day of recorded photovoltaics: one chunk, typed long rows."""
    session = _FakeSession()
    frame = _client(session).get_data(
        "Photovoltaics", start="2026-11-16", end="2026-11-16"
    )
    assert session.gets == [
        "chart_data/4068/DE/index_hour.json",
        f"chart_data/4068/DE/4068_DE_hour_{PV_EARLIER}.json",
    ]
    assert list(frame.columns) == core._COLUMNS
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
    recorded = _fixture(f"4068_DE_hour_{PV_EARLIER}.json")["series"]
    assert frame["value"].tolist() == [v for _, v in recorded]
    assert frame["value"].max() > 0


def test_index_is_memoised_per_client() -> None:
    """The index is read once per client and listed as UTC timestamps."""
    session = _FakeSession()
    client = _client(session)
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
    """No start: the latest chunk; SMARD's trailing nulls are dropped."""
    session = _FakeSession()
    client = _client(session)
    frame = client.get_data(4068)
    assert session.gets[-1] == f"chart_data/4068/DE/4068_DE_hour_{PV_LAST}.json"
    recorded = _fixture(f"4068_DE_hour_{PV_LAST}.json")["series"]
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
    """The day the clocks go back has 25 hours, two of them at 02:00 local."""
    frame = _client(_FakeSession()).get_data(410, start="2026-10-25", end="2026-10-25")
    assert len(frame) == 25
    assert frame["date"].is_unique
    local = frame["date_local"].dt.strftime("%H:%M")
    assert (local == "02:00").sum() == 2
    assert set(frame["filter_name"]) == {"Total (grid load)"}


def test_daily_resolution() -> None:
    """Daily values: a yearly chunk, dated at local midnight."""
    frame = _client(_FakeSession()).get_data(
        410, resolution="day", start="2026-01-01", end="2026-01-05"
    )
    assert len(frame) == 5
    assert frame["date_local"].iloc[0] == pd.Timestamp("2026-01-01", tz="Europe/Berlin")
    assert set(frame["resolution"]) == {"day"}


def test_range_across_chunks_and_filters() -> None:
    """Several filters, a range over two chunks, unknown id without name."""
    week = 7 * 24 * HOUR_MS
    t0 = 1_700_000_000_000
    routes = {
        **_synthetic(
            4067, "AT", {t0: _hours(t0, 1, 2, 3), t0 + week: _hours(t0 + week, 4, 5)}
        ),
        **_synthetic(
            999, "AT", {t0: _hours(t0, 7.5), t0 + week: _hours(t0 + week, 8.5)}
        ),
    }
    session = _FakeSession(routes)
    start = pd.Timestamp(t0 + HOUR_MS, unit="ms", tz="UTC")
    end = pd.Timestamp(t0 + week, unit="ms", tz="UTC")
    frame = _client(session).get_data("4067,999", "at", start=start, end=end)
    assert frame[frame["filter"] == 4067]["value"].tolist() == [2, 3, 4]
    unknown = frame[frame["filter"] == 999]
    assert unknown["value"].tolist() == [8.5]
    assert unknown["filter_name"].isna().all()
    assert unknown["unit"].isna().all()
    with pytest.raises(ValueError, match="after end"):
        _client(session).get_data(4067, "AT", start="2026-02-01", end="2026-01-01")


def test_tidy_and_polars() -> None:
    """The tidy shape (UTC dates) and polars output."""
    client = _client(_FakeSession())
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
    """Price series carry EUR/MWh; the licensing note is logged once per client."""
    t0 = 1_700_000_000_000
    # Synthetic prices: made-up values, not SMARD data.
    session = _FakeSession(
        _synthetic(4169, "DE-LU", {t0: _hours(t0, 12.5, -3.0, None)})
    )
    client = _client(session)
    with caplog.at_level(logging.WARNING, logger="pysmard"):
        first = client.get_data("Price: Germany/Luxembourg", "DE-LU")
        client.get_data(4169, "DE-LU")
    assert first["value"].tolist() == [12.5, -3.0]
    assert set(first["unit"]) == {"EUR/MWh"}
    notes = [r for r in caplog.records if "datennutzung" in r.getMessage()]
    assert len(notes) == 1


def test_latest_falls_back_to_previous_chunk() -> None:
    """The latest value; a chunk without values yet falls back to the one before."""
    week = 7 * 24 * HOUR_MS
    t0 = 1_700_000_000_000
    routes = _synthetic(
        4067,
        "DE",
        {t0: _hours(t0, 1, 2, 3, None), t0 + week: _hours(t0 + week, None, None)},
    )
    client = _client(_FakeSession(routes))
    row = client.latest("Wind onshore")
    assert row["value"].tolist() == [3]
    assert row["date"].iloc[0] == pd.Timestamp(t0 + 2 * HOUR_MS, unit="ms", tz="UTC")
    recorded = _client(_FakeSession()).latest("4068", tidy=True)
    series = _fixture(f"4068_DE_hour_{PV_LAST}.json")["series"]
    last = next(ms for ms, v in reversed(series) if v is not None)
    assert recorded["date"].iloc[0] == pd.Timestamp(last, unit="ms", tz="UTC")
    assert "date_local" not in recorded.columns
    single = _synthetic(4067, "LU", {t0: _hours(t0, None)})
    assert _client(_FakeSession(single)).latest(4067, "LU").empty


# --------------------------------------------------------------------------- #
# Errors and retries
# --------------------------------------------------------------------------- #
def test_404_means_no_data() -> None:
    """SMARD answers 404 for a combination it does not serve."""
    with pytest.raises(
        SMARDError, match="no data for the index of filter 4068, AT, week"
    ):
        _client(_FakeSession()).get_data(4068, "AT", "week")


@pytest.mark.parametrize(
    ("reply", "match"),
    [
        (_Resp(400, "bad"), "HTTP 400"),
        (_Resp(200, "<html>"), "not JSON"),
        (_Resp(200, [1, 2]), "unexpected answer"),
        (_Resp(200, {"stamps": []}), "no timestamps list"),
    ],
)
def test_bad_index_answers(reply: _Resp, match: str) -> None:
    """Errors and answers of the wrong shape raise SMARDError."""
    session = _FakeSession({"chart_data/4068/DE/index_hour.json": reply})
    with pytest.raises(SMARDError, match=match):
        _client(session).index(4068)


def test_chunk_without_series() -> None:
    """A chunk without a series list raises SMARDError."""
    routes = _synthetic(4068, "DE", {5: []})
    routes["chart_data/4068/DE/4068_DE_hour_5.json"] = _Resp(200, {"meta_data": {}})
    with pytest.raises(SMARDError, match="no series list"):
        _client(_FakeSession(routes)).get_data(4068)


def test_server_errors_are_retried(sleeps: list[float]) -> None:
    """A 503 and a dropped connection are retried, then the answer is used."""
    path = "chart_data/4068/DE/index_hour.json"
    good = _Resp(200, {"timestamps": [1, 2]})
    session = _FakeSession(
        {
            path: [
                _Resp(503, "busy", {"Retry-After": "2"}),
                requests.ConnectionError("reset"),
                good,
            ]
        }
    )
    assert len(_client(session).index(4068)) == 2
    assert session.gets.count(path) == 3
    assert 2.0 in sleeps


# --------------------------------------------------------------------------- #
# Table data
# --------------------------------------------------------------------------- #
def _table_routes() -> dict[str, Reply]:
    """A quarter-hour index holding the recorded table week."""
    return {
        "chart_data/1225/DE/index_quarterhour.json": _Resp(
            200, {"timestamps": [TABLE_WEEK - 7 * 24 * HOUR_MS, TABLE_WEEK]}
        )
    }


def test_table_data() -> None:
    """The recorded table chunk, chosen by start, by date or as the latest."""
    session = _FakeSession(_table_routes())
    client = _client(session)
    frame = client.table_data("Wind offshore")
    values = _fixture(f"table_1225_DE_quarterhour_{TABLE_WEEK}.json")["series"][0][
        "values"
    ]
    assert frame["value"].tolist() == [v["versions"][0]["value"] for v in values]
    assert list(frame.columns) == [*core._COLUMNS, "version"]
    assert set(frame["resolution"]) == {"quarterhour"}
    assert frame["version"].isna().all()
    assert client.table_data(1225, timestamp=TABLE_WEEK).equals(frame)
    assert client.table_data(1225, timestamp="2022-03-23").equals(frame)
    assert client.table_data(1225, timestamp="2000-01-01").empty
    with pytest.raises(ValueError, match="one filter"):
        client.table_data("1225,410")


def test_table_data_versions_and_bad_answers() -> None:
    """Several versions give several rows; a missing series list raises."""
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
    client = _client(_FakeSession({**_table_routes(), path: _Resp(200, versions)}))
    frame = client.table_data(1225)
    assert frame["version"].tolist() == ["a", "b"]
    empty = _client(_FakeSession({**_table_routes(), path: _Resp(200, {"series": []})}))
    assert empty.table_data(1225).empty
    broken = _client(_FakeSession({**_table_routes(), path: _Resp(200, {"rows": []})}))
    with pytest.raises(SMARDError, match="no series list"):
        broken.table_data(1225)


# --------------------------------------------------------------------------- #
# Files and incremental updates
# --------------------------------------------------------------------------- #
def test_writers(tmp_path: Path) -> None:
    """CSV, Excel, Parquet and JSON are written."""
    client = _client(_FakeSession())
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


def _three(t0: int, *values: float) -> dict[str, Reply]:
    """Routes for a synthetic wind series with one chunk."""
    return _synthetic(4067, "DE", {t0: _hours(t0, *values)})


@pytest.mark.parametrize("tidy", [False, True])
def test_update_csv(tmp_path: Path, *, tidy: bool) -> None:
    """Create, then add new rows and revisions, then report up to date."""
    t0 = 1_700_000_000_000
    path = tmp_path / "wind.csv"
    start = pd.Timestamp(t0, unit="ms", tz="UTC")
    created = _client(_FakeSession(_three(t0, 1, 2))).update_csv(
        path, 4067, start=start, tidy=tidy
    )
    assert len(created) == 2
    client = _client(_FakeSession(_three(t0, 1, 2.5, 3)))
    delta = client.update_csv(path, 4067, tidy=tidy)
    assert delta["value"].tolist() == [2.5, 3]
    stored = pd.read_csv(path)
    assert stored["value"].tolist() == [1, 2.5, 3]
    assert pd.to_datetime(stored["date"], utc=True).is_monotonic_increasing
    assert client.update_csv(path, 4067, tidy=tidy).empty
    fresh = _client(_FakeSession(_three(t0, 1, 2.5, 3, 4)))
    new = fresh.new_observations(path, 4067, start=start, tidy=tidy)
    assert new["value"].tolist() == [4]


def test_update_csv_edges(tmp_path: Path) -> None:
    """Nothing fetched writes nothing; a foreign CSV is refused."""
    path = tmp_path / "none.csv"
    empty = _client(_FakeSession(_synthetic(4067, "DE", {5: []})))
    assert empty.update_csv(path, 4067).empty
    assert not path.exists()
    foreign = tmp_path / "foreign.csv"
    foreign.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SMARD extract"):
        empty.update_csv(foreign, 4067)
    blank = tmp_path / "blank.csv"
    blank.write_text("filter,date\n,\n", encoding="utf-8")
    assert core._last_date(blank) is None


def test_new_observations_against_frame() -> None:
    """Against a frame, unchanged rows are left out."""
    t0 = 1_700_000_000_000
    client = _client(_FakeSession(_three(t0, 1, 2)))
    prior = client.get_data(4067)
    assert client.new_observations(prior, 4067).empty
    assert len(client.new_observations(prior.iloc[:1], 4067)) == 1


# --------------------------------------------------------------------------- #
# Command line
# --------------------------------------------------------------------------- #
@pytest.fixture
def cli_session(monkeypatch: pytest.MonkeyPatch) -> _FakeSession:
    """Make every CLI client use one fake session."""
    # The recorded index lists a week between the two recorded chunks.
    gap = "chart_data/4068/DE/4068_DE_hour_1795388400000.json"
    session = _FakeSession({**_table_routes(), gap: _Resp(200, {"series": []})})
    monkeypatch.setattr(core, "SMARD", lambda: _client(session))
    return session


def _cli(*args: str) -> Any:
    """Run a CLI command through fire."""
    return fire.Fire(core._Cli, command=list(args))


def test_cli_commands(
    cli_session: _FakeSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every subcommand works on the fake service."""
    monkeypatch.chdir(tmp_path)
    text = _cli("data", "4068", "--start", "2026-11-16", "--end", "2026-11-16")
    assert "Photovoltaics" in text
    assert "Wrote 24 rows" in _cli(
        "data",
        "Photovoltaics",
        "--start",
        "2026-11-16",
        "--end",
        "2026-11-16",
        "--tidy",
        "--out",
        "pv.csv",
    )
    assert (tmp_path / "outputs" / "pv.csv").exists()
    assert "Photovoltaics" in _cli("latest", "4068")
    assert "Schweden 4" in _cli("filters", "--category", "price")
    assert "Wind onshore" in _cli("filters", "--query", "wind")
    assert _cli("index", "4068").splitlines()[-1] == "2026-11-29T23:00:00+00:00"
    assert "Wind offshore" in _cli("table", "1225", "--timestamp", str(TABLE_WEEK))
    assert "Wind offshore" in _cli("table", "1225", "--timestamp", "2022-03-23")
    status = _cli("update-csv", "pv_up.csv", "4068", "--start", "2026-11-16")
    assert "new/revised rows" in status
    assert "0 new/revised rows" in _cli("update-csv", "pv_up.csv", "4068")
    assert cli_session.gets


def test_main_exits_1_on_expected_errors(
    cli_session: _FakeSession,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An expected error prints one line and exits with code 1."""
    monkeypatch.setattr(sys, "argv", ["smard", "data", "nonsense filter"])
    with pytest.raises(SystemExit) as info:
        core.main()
    assert info.value.code == 1
    assert "Error: No SMARD filter" in capsys.readouterr().err
    monkeypatch.setattr(
        sys, "argv", ["smard", "data", "4068", "--region", "AT", "--resolution", "week"]
    )
    with pytest.raises(SystemExit):
        core.main()
    assert "HTTP 404" in capsys.readouterr().err


# --------------------------------------------------------------------------- #
# Live
# --------------------------------------------------------------------------- #
@pytest.mark.live
def test_live_smoke() -> None:
    """One small chunk of grid load from the real service (two requests)."""
    frame = SMARD().get_data(410, "DE", "hour")
    assert not frame.empty
    assert set(frame["unit"]) == {"MWh"}
    assert frame["value"].between(10_000, 120_000).all()
