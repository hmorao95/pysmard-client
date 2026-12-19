"""
This module provides fakes of SMARD's answers and of requests, shared by the tests.

A fake session answers from ``tests/fixtures`` (see its ``NOTICE.md``) or
from routes a test sets up. Price answers are always synthetic.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import json  # For reading fixtures and encoding bodies
from pathlib import Path  # For the fixtures folder
from typing import Any, cast  # For loose JSON types and the session cast

import requests  # For the session type the client is given

from pysmard import SMARD, client  # For the client and its base URL

FIXTURES = Path(__file__).parent / "fixtures"

# Chunk starts of the recorded fixtures (milliseconds, UTC).
PV_LAST = 1795993200000  # Monday 2026-11-30 00:00 Berlin
PV_EARLIER = 1794783600000  # Monday 2026-11-16 00:00 Berlin
LOAD_DST = 1792360800000  # Monday 2026-10-19 00:00 Berlin (week of the DST end)
LOAD_2026 = 1767222000000  # 2026-01-01 00:00 Berlin (daily chunk)
TABLE_WEEK = 1647817200000  # Monday 2022-03-21 00:00 Berlin
HOUR_MS = 3_600_000


def load_fixture(name: str) -> dict[str, Any]:
    """This function reads a fixture answer."""
    payload: dict[str, Any] = json.loads((FIXTURES / name).read_text("utf-8"))
    return payload


class FakeResponse:
    """This class is a minimal stand-in for :class:`requests.Response`."""

    def __init__(
        self, status: int, payload: object, headers: dict[str, str] | None = None
    ) -> None:
        """This method stores the status, body and headers."""
        self.status_code = status
        self.payload = payload
        self.headers = headers or {}
        self.text = payload if isinstance(payload, str) else json.dumps(payload)
        self.content = self.text.encode()  # a body, so wrapkit records the answer

    def json(self) -> Any:
        """This method decodes the body."""
        if isinstance(self.payload, str):
            return json.loads(self.payload)
        return self.payload


Reply = FakeResponse | Exception | list[Any]


def fixture_name(path: str) -> str:
    """This function maps a SMARD path to the fixture file that records it."""
    kind, fid, region, name = path.split("/")
    if name.startswith("index_"):
        return f"index_{fid}_{region}_{name[len('index_') :]}"
    return f"table_{name}" if kind == "table_data" else name


class FakeSession:
    """This class answers GETs from routes, then the fixtures, else 404; records calls."""

    def __init__(self, routes: dict[str, Reply] | None = None) -> None:
        """This method keeps the routes (paths below BASE_URL)."""
        self.routes = dict(routes or {})
        self.gets: list[str] = []
        self.headers: dict[str, str] = {}

    def get(self, url: str, **_kwargs: Any) -> FakeResponse:
        """This method answers a GET."""
        assert url.startswith(client.BASE_URL)
        path = url[len(client.BASE_URL) :]
        self.gets.append(path)
        reply = self.routes.get(path)
        if isinstance(reply, list):  # a queue of answers
            reply = reply.pop(0)
        if reply is None:
            file = FIXTURES / fixture_name(path)
            reply = (
                FakeResponse(200, load_fixture(file.name))
                if file.exists()
                else FakeResponse(404, "<html>Not found</html>")
            )
        if isinstance(reply, Exception):
            raise reply
        return reply


def make_client(session: FakeSession, **kwargs: Any) -> SMARD:
    """This function builds a client on a fake session."""
    return SMARD(session=cast("requests.Session", session), **kwargs)


def synthetic(
    fid: int, region: str, chunks: dict[int, list[list[Any]]], resolution: str = "hour"
) -> dict[str, Reply]:
    """This function builds the routes for a synthetic series: an index and one answer per chunk."""
    routes: dict[str, Reply] = {
        f"chart_data/{fid}/{region}/index_{resolution}.json": FakeResponse(
            200, {"timestamps": sorted(chunks)}
        )
    }
    for start, series in chunks.items():
        path = f"chart_data/{fid}/{region}/{fid}_{region}_{resolution}_{start}.json"
        routes[path] = FakeResponse(
            200, {"meta_data": {"version": 1}, "series": series}
        )
    return routes


def hours(start: int, *values: float | None) -> list[list[Any]]:
    """This function builds hourly ``[ms, value]`` pairs from ``start``."""
    return [[start + i * HOUR_MS, v] for i, v in enumerate(values)]


def table_routes() -> dict[str, Reply]:
    """This function builds a quarter-hour index holding the recorded table week."""
    return {
        "chart_data/1225/DE/index_quarterhour.json": FakeResponse(
            200, {"timestamps": [TABLE_WEEK - 7 * 24 * HOUR_MS, TABLE_WEEK]}
        )
    }
