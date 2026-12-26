"""
This module provides the client for SMARD, the electricity market data of the Bundesnetzagentur.

SMARD (https://www.smard.de) publishes German, Austrian and Luxembourg
electricity generation by source, consumption, forecasts and day-ahead market
prices. Its charts read static JSON files below ``https://www.smard.de/app/``;
there is no official API document, but the community OpenAPI description
(https://github.com/bundesAPI/smard-api) lists the three kinds of file:

* ``chart_data/{filter}/{region}/index_{resolution}.json``: the start
  (milliseconds since 1970, UTC) of every data chunk of a series;
* ``chart_data/{filter}/{region}/{filter}_{region}_{resolution}_{timestamp}.json``:
  one chunk, ``{"meta_data": ..., "series": [[ms, value or null], ...]}``;
* ``table_data/{filter}/{region}/{filter}_{region}_quarterhour_{timestamp}.json``:
  the quarter-hour table behind some charts (older weeks only).

A "filter" is a series id (``4068`` is photovoltaics, ``410`` the grid load,
``4169`` the DE/LU day-ahead price; see :data:`pysmard.FILTERS`), a region is
a country, control area or market area, and a resolution is ``quarterhour``,
``hour``, ``day``, ``week``, ``month`` or ``year``. Hourly and quarter-hour
chunks hold a week, the coarser ones a year.

:class:`SMARD` hides that behind a small, typed client:

  * :meth:`SMARD.get_data` reads the chunk index (once per client), fetches
    only the chunks that cover the dates asked for, and returns one row per
    interval with a UTC ``date``, the same instant in Europe/Berlin time, the
    filter id and name, region, resolution, value and unit;
  * :meth:`SMARD.latest` returns the latest published value of each series;
  * :meth:`SMARD.index` lists the chunks of a series;
  * :meth:`SMARD.table_data` reads one quarter-hour table chunk;
  * :func:`find_filters`, :func:`filter_id` and :func:`filters` look ids up
    by English or German name;
  * :meth:`SMARD.update_csv` and :meth:`SMARD.new_observations` keep a long
    CSV current with new and revised rows.

SMARD publishes no request limit, API terms or robots.txt, so every request
waits on one throttle held to a conservative one request a second
(:data:`SMARD_LIMIT`). Nothing is stored on disk: every call goes to SMARD;
the only memo is each client's chunk indexes, in memory.

This is the only module that makes HTTP requests.

Data source (no key):
    https://www.smard.de

Example:
    >>> from pysmard import SMARD
    >>> smard = SMARD()
    >>> smard.get_data(4068, "DE", "hour", start="2026-11-01", end="2026-11-07")
    >>> smard.latest("Wind onshore")
"""

from __future__ import annotations  # For postponed evaluation of annotations

from pathlib import Path  # For the output paths
from typing import (
    TYPE_CHECKING,  # For imports needed only by the type checker
    Any,  # For loose JSON and option types
    Literal,  # For the as_polars overload flags
    overload,  # For the signatures per output type
    override,  # For marking the BaseClient hooks
)

import pandas as pd  # For the data frames returned

# Shared plumbing of the wrappers (the client base, logging, CLI, frames).
from wrapkit.client import BaseClient  # For the shared HTTP client base
from wrapkit.http import RateLimit  # For the request limit
from wrapkit.incremental import (
    read_existing,  # For reading a stored extract back
    select_new,  # For the new and revised rows
    update_frame,  # For the CSV update
)
from wrapkit.io import write_frame  # For writing datasets to files
from wrapkit.log import package_logger  # For the package's logger

from pysmard.exceptions import SMARDError  # For the errors the client raises
from pysmard.filters import (
    FILTERS,  # For the price flags
    _filter_ids,  # For parsing filter arguments
    filter_id,  # For the filter_id method
    filters,  # For the filters method
)
from pysmard.frames import (
    _KEYS,  # For the row key columns
    _empty,  # For empty results
    _finish,  # For the output options
    _series_rows,  # For chart chunk rows
    _table_rows,  # For table chunk rows
    _to_tidy,  # For the tidy shape
    _typed,  # For typing the long frame
)
from pysmard.incremental import (
    _refuse_forecast,  # For files that hold the forecast load as the load
    _spans,  # For where an update resumes
)
from pysmard.periods import _bound, _chunks_for, _ms  # For range bounds and chunks
from pysmard.selection import _region, _resolution  # For the argument checks

if TYPE_CHECKING:
    # Imported only for type checking; these names are used purely in annotations.
    from collections.abc import Mapping  # For option mappings in annotations

    # polars is an optional extra, imported lazily at runtime (as_polars).
    import polars as pl  # For the polars return types
    import requests  # For the session type

# Package name, also the logger name.
_PACKAGE = "pysmard"

#: Root of the files behind SMARD's charts.
BASE_URL = "https://www.smard.de/app/"

#: The request limit. SMARD publishes none (no API terms, and
#: https://www.smard.de/robots.txt answers 404, checked 2026-12-05), so the
#: client keeps to a conservative one request a second.
SMARD_LIMIT = RateLimit(
    requests_per_second=1,
    source=(
        "no published limit; smard.de publishes no API terms or robots.txt "
        "(checked 2026-12-05); conservative choice"
    ),
)

# Throttle key: every client in the process shares one request history.
_HOST = "www.smard.de"

# Where SMARD states its terms, including the open status of price data.
_TERMS_URL = "https://www.smard.de/home/datennutzung"

_HTTP_NOT_FOUND = 404
_HTTP_ERROR = 400

_log = package_logger(_PACKAGE)


def _place(options: Mapping[str, Any]) -> tuple[str, str]:
    """
    This function returns the region and resolution of :meth:`SMARD.get_data` arguments.

    Args:
        options (Mapping[str, Any]): The arguments.

    Returns:
        tuple[str, str]: Both as SMARD spells them, or :meth:`SMARD.get_data`'s
        defaults.
    """
    region = _region(options.get("region", "DE"))
    return region, _resolution(options.get("resolution", "hour"))


# --------------------------------------------------------------------------- #
# Client
# --------------------------------------------------------------------------- #
class SMARD(BaseClient):
    """
    This class is the client for the SMARD chart data of the Bundesnetzagentur.

    Construct once and reuse. Requests share one HTTP session and wait on one
    throttle held to :data:`SMARD_LIMIT` (one request a second), shared by
    every client in the process. Every call goes to SMARD; the only memo is
    the chunk index of each series asked for, kept in memory by this client
    (a new chunk appears each week, so make a new client to see it in a
    long-running process, or call :meth:`clear`).

    Args:
        timeout (float): Seconds to wait for an answer.
        requests_per_second (float | None): Request rate, at most one a
            second; ``None`` or ``0`` for that rate. A faster one raises
            :class:`~wrapkit.http.RateLimitError`.
        max_retries (int): Retries for 429 and 5xx answers and dropped
            connections.
        session (requests.Session | None): Optional pre-built HTTP session,
            used as passed.

    The session, User-Agent, timeout, retries and throttle come from
    :class:`wrapkit.client.BaseClient`; use the client in a ``with`` block,
    or call ``close()``, to close a session it created.
    """

    distribution = "pysmard-client"
    project_url = "https://github.com/hmorao95/pysmard-client"
    default_base_url = BASE_URL
    default_timeout = 60.0
    rate_limit = SMARD_LIMIT
    throttle_key = _HOST
    logger = _log
    error_class = SMARDError
    # A caller's session keeps its own User-Agent; the client's goes on a
    # session it creates (and on a caller's that still has requests' own).
    force_user_agent = False

    def __init__(
        self,
        timeout: float = 60.0,
        requests_per_second: float | None = None,
        max_retries: int = 3,
        session: requests.Session | None = None,
    ) -> None:
        """
        This method sets up the client; no request is sent.

        Args:
            timeout (float): Seconds to wait for an answer.
            requests_per_second (float | None): Request rate, at most the
                limit's; ``None`` for the limit's rate.
            max_retries (int): Retries for 429 and 5xx answers and dropped
                connections.
            session (requests.Session | None): Optional pre-built HTTP session.

        Raises:
            RateLimitError: If ``requests_per_second`` is faster than
                :data:`SMARD_LIMIT`.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by wrapkit's Throttle
        # BaseClient builds the throttle: SMARD_LIMIT, shared under _HOST.
        super().__init__(
            timeout=timeout,
            requests_per_second=requests_per_second,
            max_retries=max_retries,
            session=session,
        )
        if session is None:
            # A session the client creates carries its User-Agent itself.
            self.session.headers["User-Agent"] = self.user_agent
        self.limit = SMARD_LIMIT
        # Chunk starts (ms) by (filter, region, resolution), in memory only.
        self._index: dict[tuple[int, str, str], list[int]] = {}
        self._price_noted = False

    def clear(self) -> None:
        """This method forgets the chunk indexes this client has read."""
        self._index.clear()

    # ------------------------------------------------------------------ #
    # HTTP
    # ------------------------------------------------------------------ #
    @override
    def _announce(
        self,
        method: str,
        label: str,
        pairs: list[tuple[str, Any]],
        body: object = None,
    ) -> None:
        """
        This method logs nothing before a request: wrapkit's answer line names it.

        The client never logged a request line; the DEBUG line wrapkit
        writes for each answer (``HTTP 200 for <what> in 0.12s``) is its log
        of every request.

        Args:
            method (str): The HTTP method.
            label (str): What is asked.
            pairs (list[tuple[str, Any]]): The query (none).
            body (object): Unused: a GET has no body.
        """
        del method, label, pairs, body

    @override
    def _check(self, resp: requests.Response, label: str) -> None:
        """
        This method raises :class:`SMARDError` for an HTTP error other than 404.

        A 404 passes: :meth:`_get` reports it as "no data", with the path.

        Args:
            resp (requests.Response): The final answer (after retries).
            label (str): What is asked.

        Raises:
            SMARDError: For a status of 400 or more, other than 404.
        """
        if resp.status_code >= _HTTP_ERROR and resp.status_code != _HTTP_NOT_FOUND:
            msg = f"SMARD: HTTP {resp.status_code} for {label}: {resp.text.strip()[:200]!r}"
            raise SMARDError(msg)

    @override
    def _decode_json(self, resp: requests.Response, label: str) -> Any:
        """
        This method decodes an answer, raising :class:`SMARDError` when it is not JSON.

        Args:
            resp (requests.Response): The answer.
            label (str): What is asked.

        Returns:
            Any: The decoded JSON.

        Raises:
            SMARDError: If the answer is not JSON.
        """
        try:
            return resp.json()
        except ValueError as exc:
            msg = f"SMARD answered something that is not JSON for {label}: {resp.text.strip()[:120]!r}"
            raise SMARDError(msg) from exc

    def _get(self, path: str, what: str) -> dict[str, Any]:
        """
        This method fetches one JSON file below :data:`BASE_URL`, retrying transient failures.

        Args:
            path (str): The path, such as ``chart_data/410/DE/index_hour.json``.
            what (str): What is asked, for log lines and messages.

        Returns:
            dict[str, Any]: The decoded answer.

        Raises:
            SMARDError: On 404 (SMARD has no such file: no data for that
                combination), any other HTTP error, or an answer that is not a
                JSON object.
        """
        resp = self._send("GET", path, label=what)
        if resp.status_code == _HTTP_NOT_FOUND:
            msg = f"SMARD has no data for {what} (HTTP 404: {BASE_URL}{path})."
            raise SMARDError(msg)
        payload = self._decode_json(resp, what)
        if not isinstance(payload, dict):
            msg = f"SMARD: unexpected answer for {what}: {str(payload)[:200]!r}"
            raise SMARDError(msg)
        return payload

    def _index_ms(self, fid: int, region: str, resolution: str) -> list[int]:
        """
        This method returns the chunk starts of a series, reading the index once per client.

        Args:
            fid (int): Filter id.
            region (str): Region.
            resolution (str): Resolution.

        Returns:
            list[int]: Chunk starts in milliseconds since 1970 (UTC), ascending.

        Raises:
            SMARDError: If the index has no ``timestamps`` list.
        """
        key = (fid, region, resolution)
        if key not in self._index:
            what = f"the index of filter {fid}, {region}, {resolution}"
            payload = self._get(
                f"chart_data/{fid}/{region}/index_{resolution}.json", what
            )
            stamps = payload.get("timestamps")
            if not isinstance(stamps, list):
                msg = f"SMARD: {what} has no timestamps list."
                raise SMARDError(msg)
            self._index[key] = sorted(int(t) for t in stamps)
        return self._index[key]

    def _chunk(
        self, fid: int, region: str, resolution: str, start: int
    ) -> list[dict[str, Any]]:
        """
        This method fetches one chart chunk as rows.

        Args:
            fid (int): Filter id.
            region (str): Region.
            resolution (str): Resolution.
            start (int): The chunk's start in milliseconds, from the index.

        Returns:
            list[dict[str, Any]]: From :func:`_series_rows`.
        """
        name = f"{fid}_{region}_{resolution}_{start}.json"
        what = f"filter {fid}, {region}, {resolution}, chunk {start}"
        payload = self._get(f"chart_data/{fid}/{region}/{name}", what)
        return _series_rows(payload, fid, region, resolution)

    def _note_prices(self, ids: list[int]) -> None:
        """
        This method warns once per client that SMARD's price data have an open licence.

        Args:
            ids (list[int]): The filters asked for.
        """
        if self._price_noted or not any(
            FILTERS[i].is_price for i in ids if i in FILTERS
        ):
            return
        self._price_noted = True
        _log.warning(
            "SMARD says the licensing of wholesale price data is under legal "
            "review; check %s before redistributing prices.",
            _TERMS_URL,
        )

    # ------------------------------------------------------------------ #
    # Data
    # ------------------------------------------------------------------ #
    def index(
        self, filter: object, region: str = "DE", resolution: str = "hour"
    ) -> list[pd.Timestamp]:
        """
        This method lists the chunks of a series: the UTC start of each.

        Hourly and quarter-hour chunks hold a week (from Monday 00:00
        Europe/Berlin), the others a year. The index is read once per client.

        Args:
            filter (object): One filter id or name.
            region (str): Region code (see :data:`REGIONS`).
            resolution (str): Resolution (see :data:`RESOLUTIONS`).

        Returns:
            list[pd.Timestamp]: Chunk starts in UTC, ascending.

        Raises:
            ValueError: If more than one filter is given.
        """
        ids = _filter_ids(filter)
        if len(ids) != 1:
            msg = "index() takes one filter."
            raise ValueError(msg)
        stamps = self._index_ms(ids[0], _region(region), _resolution(resolution))
        return [pd.Timestamp(t, unit="ms", tz="UTC") for t in stamps]

    def _fetch(
        self,
        filter: object,
        region: str = "DE",
        resolution: str = "hour",
        start: object = None,
        end: object = None,
        *,
        keep_missing: bool = False,
    ) -> pd.DataFrame:
        """
        This method fetches the chunks covering a range, for every filter asked for.

        Args:
            filter (object): Filter ids or names.
            region (str): Region code.
            resolution (str): Resolution.
            start (object): First instant; ``None`` for the chunk holding
                ``end`` only.
            end (object): Last instant (a date alone: its whole day); ``None``
                for no end.
            keep_missing (bool): Keep intervals SMARD has no value for.

        Returns:
            pd.DataFrame: From :func:`_typed`.

        Raises:
            ValueError: If ``start`` comes after ``end``.
        """
        ids = _filter_ids(filter)
        area = _region(region)
        res = _resolution(resolution)
        lo = None if start is None else _bound(start, end=False)
        hi = None if end is None else _bound(end, end=True)
        if lo is not None and hi is not None and lo > hi:
            msg = f"start ({lo}) is after end ({hi})."
            raise ValueError(msg)
        self._note_prices(ids)
        rows: list[dict[str, Any]] = []
        for fid in ids:
            index = self._index_ms(fid, area, res)
            picked = _chunks_for(
                index,
                None if lo is None else _ms(lo),
                None if hi is None else _ms(hi),
            )
            _log.info(
                "SMARD %s %s %s: %d of %d chunks",
                fid,
                area,
                res,
                len(picked),
                len(index),
            )
            for first in picked:
                rows.extend(self._chunk(fid, area, res, first))
        if not rows:
            return _empty()
        frame = _typed(pd.DataFrame(rows))
        keep = pd.Series(data=True, index=frame.index)
        if lo is not None:
            keep &= frame["date"] >= lo
        if hi is not None:
            keep &= frame["date"] <= hi
        if not keep_missing:
            keep &= frame["value"].notna()
        frame = frame[keep].drop_duplicates(subset=_KEYS, keep="last")
        return frame.reset_index(drop=True)

    @overload
    def get_data(
        self,
        filter: object,
        region: str = ...,
        resolution: str = ...,
        start: object = ...,
        end: object = ...,
        *,
        keep_missing: bool = ...,
        tidy: bool = ...,
        as_polars: Literal[False] = ...,
    ) -> pd.DataFrame: ...

    @overload
    def get_data(
        self,
        filter: object,
        region: str = ...,
        resolution: str = ...,
        start: object = ...,
        end: object = ...,
        *,
        keep_missing: bool = ...,
        tidy: bool = ...,
        as_polars: Literal[True],
    ) -> pl.DataFrame: ...

    def get_data(
        self,
        filter: object,
        region: str = "DE",
        resolution: str = "hour",
        start: object = None,
        end: object = None,
        *,
        keep_missing: bool = False,
        tidy: bool = False,
        as_polars: bool = False,
    ) -> pd.DataFrame | pl.DataFrame:
        """
        This method fetches the values of one or more series over a range of dates.

        Reads each series' chunk index (once per client) and fetches only the
        chunks that overlap the range: a week of hourly data is one or two
        requests after the index. At one request a second, a year of hourly
        data takes about a minute per series.

        Args:
            filter (object): Filter ids or names: one, a list, or a string
                separated by ``,`` (``"4068,4067"``, ``"Photovoltaics"``).
            region (str): Region code (see :data:`REGIONS`).
            resolution (str): ``quarterhour``, ``hour`` (default), ``day``,
                ``week``, ``month`` or ``year``.
            start (object): First instant: a date, a datetime, or text such as
                ``"2026-11-30"``, ``"20261130"``, ``"2026-11"``, ``"2026"`` or
                ``"2026-11-30T12:00"``; a time without a zone is Europe/Berlin
                time. ``None``: only the chunk holding ``end`` (the latest
                chunk without ``end``).
            end (object): Last instant, included; a year, month or day alone
                covers all of it (``"2026-11-30"`` runs to 23:59 that day).
                ``None`` for everything published.
            keep_missing (bool): Keep intervals without a value. SMARD fills
                the rest of the latest chunk with ``null``; by default those
                rows are dropped.
            tidy (bool): Return the tidy shape shared with the sibling
                wrappers: ``date`` (UTC), ``filter``, ``filter_name``,
                ``region``, ``resolution``, ``value``, ``unit``.
            as_polars (bool): Return a polars DataFrame (needs the ``polars``
                extra).

        Returns:
            pd.DataFrame | pl.DataFrame: One row per interval: ``date`` (its
            start, UTC), ``date_local`` (the same instant in Europe/Berlin
            time), ``filter``, ``filter_name``, ``region``, ``resolution``,
            ``value`` and ``unit`` (``MWh`` in the interval, or ``EUR/MWh``);
            sorted by filter and date.
        """
        frame = self._fetch(
            filter, region, resolution, start, end, keep_missing=keep_missing
        )
        return _finish(frame, tidy=tidy, as_polars=as_polars)

    @overload
    def latest(
        self,
        filter: object,
        region: str = ...,
        resolution: str = ...,
        *,
        tidy: bool = ...,
        as_polars: Literal[False] = ...,
    ) -> pd.DataFrame: ...

    @overload
    def latest(
        self,
        filter: object,
        region: str = ...,
        resolution: str = ...,
        *,
        tidy: bool = ...,
        as_polars: Literal[True],
    ) -> pl.DataFrame: ...

    def latest(
        self,
        filter: object,
        region: str = "DE",
        resolution: str = "hour",
        *,
        tidy: bool = False,
        as_polars: bool = False,
    ) -> pd.DataFrame | pl.DataFrame:
        """
        This method returns the latest published value of each series.

        Reads the latest chunk; when it holds no value yet (a new week has
        just begun), the chunk before it.

        Args:
            filter (object): Filter ids or names.
            region (str): Region code.
            resolution (str): Resolution.
            tidy (bool): Return the tidy shape.
            as_polars (bool): Return a polars DataFrame.

        Returns:
            pd.DataFrame | pl.DataFrame: One row per series with a value, in
            the shape of :meth:`get_data`.
        """
        area, res = _region(region), _resolution(resolution)
        parts = []
        for fid in _filter_ids(filter):
            frame = self._fetch(fid, area, res)
            index = self._index_ms(fid, area, res)
            if frame.empty and len(index) > 1:
                # The latest chunk holds no value yet: read the one before.
                before = pd.Timestamp(index[-1] - 1, unit="ms", tz="UTC")
                frame = self._fetch(fid, area, res, end=before)
            parts.append(frame.tail(1))
        picked = pd.concat(parts, ignore_index=True) if parts else _empty()
        return _finish(picked, tidy=tidy, as_polars=as_polars)

    def table_data(
        self, filter: object, region: str = "DE", timestamp: object = None
    ) -> pd.DataFrame:
        """
        This method reads one chunk of SMARD's quarter-hour table data.

        The table files sit beside the chart files but exist for some weeks
        only (SMARD answers 404 for recent weeks of many series); prefer
        :meth:`get_data` with ``resolution="quarterhour"``. Each value may
        come in several versions.

        Args:
            filter (object): One filter id or name.
            region (str): Region code.
            timestamp (object): The chunk: a start from the quarter-hour
                index (milliseconds or a timestamp), or any instant inside the
                week; ``None`` for the latest chunk.

        Returns:
            pd.DataFrame: The columns of :meth:`get_data` (resolution
            ``quarterhour``) plus ``version`` (SMARD's version name, often
            missing), one row per value and version.

        Raises:
            ValueError: If more than one filter is given.
            SMARDError: If the answer has no ``series`` list.
        """
        ids = _filter_ids(filter)
        if len(ids) != 1:
            msg = "table_data() takes one filter."
            raise ValueError(msg)
        fid, area, res = ids[0], _region(region), "quarterhour"
        index = self._index_ms(fid, area, res)
        if timestamp is None:
            chosen = index[-1:]
        elif isinstance(timestamp, int) and not isinstance(timestamp, bool):
            chosen = [timestamp]
        else:
            at = _ms(_bound(timestamp, end=False))
            chosen = _chunks_for(index, None, at)
        if not chosen:
            return _empty().assign(version=pd.Series(dtype="string"))
        start = chosen[0]
        name = f"{fid}_{area}_{res}_{start}.json"
        what = f"table data of filter {fid}, {area}, chunk {start}"
        payload = self._get(f"table_data/{fid}/{area}/{name}", what)
        blocks = payload.get("series")
        if not isinstance(blocks, list):
            msg = f"SMARD: {what} has no series list."
            raise SMARDError(msg)
        rows = _table_rows(blocks, fid, area)
        if not rows:
            return _empty().assign(version=pd.Series(dtype="string"))
        typed = _typed(pd.DataFrame(rows))
        typed["version"] = typed["version"].astype("string")
        return typed

    # ------------------------------------------------------------------ #
    # Filters
    # ------------------------------------------------------------------ #
    @staticmethod
    def filters(category: str | None = None, query: str = "") -> pd.DataFrame:
        """
        This method returns the filter table (see :func:`filters`); no request is sent.

        Args:
            category (str | None): Keep one category only.
            query (str): Keep the filters whose name contains this text.

        Returns:
            pd.DataFrame: ``filter``, ``name``, ``name_de``, ``category``,
            ``unit``.
        """
        return filters(category, query)

    @staticmethod
    def filter_id(name: object) -> int:
        """
        This method returns the id of a filter given by id or name (see :func:`filter_id`).

        Args:
            name (object): An id or an English or German name.

        Returns:
            int: The id.
        """
        return filter_id(name)

    # ------------------------------------------------------------------ #
    # Export
    # ------------------------------------------------------------------ #
    def _pandas(self, filter: object, options: Mapping[str, Any]) -> pd.DataFrame:
        """
        This method fetches values as a pandas frame, for the writers and updates.

        Args:
            filter (object): Filter ids or names.
            options (Mapping[str, Any]): :meth:`get_data` arguments;
                ``as_polars`` is ignored.

        Returns:
            pd.DataFrame: The result of :meth:`get_data` in pandas.
        """
        kwargs = {k: v for k, v in options.items() if k not in {"as_polars", "tidy"}}
        frame = self._fetch(filter, **kwargs)
        return _to_tidy(frame) if options.get("tidy") else frame

    def _write(
        self,
        path: str | Path,
        fmt: Literal["csv", "excel", "parquet", "json"],
        filter: object,
        **kwargs: Any,
    ) -> Path:
        """
        This method fetches values and writes them to a file.

        Args:
            path (str | Path): Destination.
            fmt (Literal["csv", "excel", "parquet", "json"]): File format.
            filter (object): Filter ids or names.
            **kwargs (Any): Further :meth:`get_data` arguments.

        Returns:
            Path: The path written.
        """
        frame = self._pandas(filter, kwargs)
        written = write_frame(frame, path, fmt)
        _log.info("Wrote %d rows to %s", len(frame), written)
        return written

    def to_csv(self, path: str | Path, filter: object, **kwargs: Any) -> Path:
        """
        This method fetches values and writes them to a CSV file (dates in ISO 8601 with offset).

        Args:
            path (str | Path): Destination.
            filter (object): Filter ids or names.
            **kwargs (Any): Further :meth:`get_data` arguments (``region``,
                ``resolution``, ``start``, ``end``, ``tidy``, ...).

        Returns:
            Path: The path written.
        """
        return self._write(path, "csv", filter, **kwargs)

    def to_excel(self, path: str | Path, filter: object, **kwargs: Any) -> Path:
        """
        This method fetches values and writes them to an Excel workbook.

        Excel has no time zones: ``date`` is written as UTC wall time and
        ``date_local`` as Berlin wall time.

        Args:
            path (str | Path): Destination ``.xlsx``.
            filter (object): Filter ids or names.
            **kwargs (Any): Further :meth:`get_data` arguments.

        Returns:
            Path: The path written.
        """
        return self._write(path, "excel", filter, **kwargs)

    def to_parquet(self, path: str | Path, filter: object, **kwargs: Any) -> Path:
        """
        This method fetches values and writes them to a Parquet file.

        Args:
            path (str | Path): Destination ``.parquet``.
            filter (object): Filter ids or names.
            **kwargs (Any): Further :meth:`get_data` arguments.

        Returns:
            Path: The path written.
        """
        return self._write(path, "parquet", filter, **kwargs)

    def to_json(self, path: str | Path, filter: object, **kwargs: Any) -> Path:
        """
        This method fetches values and writes them to a JSON file (one record per row).

        Args:
            path (str | Path): Destination ``.json``.
            filter (object): Filter ids or names.
            **kwargs (Any): Further :meth:`get_data` arguments.

        Returns:
            Path: The path written.
        """
        return self._write(path, "json", filter, **kwargs)

    # ------------------------------------------------------------------ #
    # Incremental update
    # ------------------------------------------------------------------ #
    def new_observations(
        self,
        existing: pd.DataFrame | str | Path,
        filter: object,
        *,
        include_revisions: bool = True,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """
        This method fetches only the values missing from an already-extracted set.

        The file-free building block behind :meth:`update_csv`: fetches with
        :meth:`get_data` and returns the rows whose key (filter, region,
        resolution, date) is not in ``existing``, plus, with
        ``include_revisions``, rows whose value has changed. Pass the same
        ``tidy`` setting as the extract.

        Args:
            existing (pd.DataFrame | str | Path): The prior extract, or a path
                to its CSV (a missing file counts as empty).
            filter (object): Filter ids or names.
            include_revisions (bool): Also return revised rows.
            **kwargs (Any): Further :meth:`get_data` arguments (``region``,
                ``resolution``, ``start``, ``end``, ``tidy``, ...).

        Returns:
            pd.DataFrame: The new (and revised) rows.

        Raises:
            ValueError: If measured load (410) is asked for and ``existing``
                holds its forecast (411) instead (see :meth:`update_csv`).
        """  # ruff: ignore[extraneous-docstring-exception] - raised by _refuse_forecast
        ids = _filter_ids(filter)
        fresh = self._pandas(ids, kwargs)
        prior = read_existing(existing, fresh, ["value"])
        source = existing if isinstance(existing, str | Path) else "The extract"
        _refuse_forecast(prior, ids, *_place(kwargs), source)
        new = select_new(
            fresh,
            prior,
            _KEYS,
            ["value"],
            include_revisions=include_revisions,
        )
        _log.info("%d new/revised values versus the existing extract", len(new))
        return new

    def _resume(
        self,
        path: Path,
        ids: list[int],
        spans: pd.DataFrame,
        lookback_days: int,
        options: Mapping[str, Any],
    ) -> pd.DataFrame:
        """
        This method fetches what :meth:`update_csv` compares with a stored file.

        A series the file holds is fetched from ``lookback_days`` before the
        last stored value of the series that lags most, or before today when
        every series runs ahead of it (forecasts); one it holds no value of,
        from the first date in the file. Nothing is fetched from before that
        date.

        Args:
            path (Path): The CSV, for the log.
            ids (list[int]): The filters asked for.
            spans (pd.DataFrame): The dates it covers, from :func:`_spans`.
            lookback_days (int): Days re-fetched before the last stored value.
            options (Mapping[str, Any]): :meth:`get_data` arguments, without a
                ``start``.

        Returns:
            pd.DataFrame: The rows of all the filters, sorted like those of
            :meth:`get_data`.
        """
        area, res = _place(options)
        last = spans["last"].dropna()
        resume = min([*last, pd.Timestamp.now("UTC")])
        first = spans["first"].min()
        recent = max(first, resume - pd.Timedelta(days=max(0, int(lookback_days))))
        parts = []
        for fid in sorted(ids):
            held = (fid, area, res) in last.index
            if not held:
                _log.info(
                    "%s holds no values of filter %s, %s, %s yet: fetching from %s",
                    path,
                    fid,
                    area,
                    res,
                    first,
                )
            start = recent if held else first
            parts.append(self._pandas(fid, {**options, "start": start}))
        filled = [part for part in parts if not part.empty]
        return pd.concat(filled, ignore_index=True) if filled else parts[0]

    def update_csv(
        self,
        path: str | Path,
        filter: object,
        lookback_days: int = 7,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """
        This method updates a CSV incrementally with new and revised values.

        On the first run the whole range is written (from ``start``, or the
        latest chunk). Later runs re-fetch from ``lookback_days`` days before
        the last stored value of the series that lags most (SMARD revises
        recent values as better data arrive), so a weekly run of hourly data
        is one or two chunk requests per series. When every series runs ahead
        of today (forecasts), the days count from today. A filter, region or
        resolution the file does not hold yet is fetched from the first date
        in the file. No update reaches further back than that date; pass
        ``start`` for an earlier one. New rows are appended,
        changed values overwrite stale ones, and stored history is kept. The
        update is wrapkit's ``update_frame``: the file is sorted by the key
        and has the same bytes on every run. Use the same options (``tidy``
        included) on every run: a file with other columns raises
        ``wrapkit.incremental.SchemaChangeError``.

        Args:
            path (str | Path): CSV to create or update in place.
            filter (object): Filter ids or names.
            lookback_days (int): Days re-fetched before the last stored value.
            **kwargs (Any): Further :meth:`get_data` arguments (``region``,
                ``resolution``, ``start``, ``end``, ``tidy``, ...). An
                explicit ``start`` overrides the look-back.

        Returns:
            pd.DataFrame: The rows newly added or revised; empty when the file
            was already up to date.

        Raises:
            ValueError: If measured load (410) is asked for and the file holds
                its forecast (411) instead: up to version 0.1.0 the name
                ``"Netzlast"`` gave the forecast. Nothing is written.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by _refuse_forecast
        path = Path(path)
        ids = _filter_ids(filter)
        spans = _spans(path)
        _refuse_forecast(spans.index.to_frame(), ids, *_place(kwargs), path)
        if kwargs.get("start") is None and not spans.empty:
            fresh = self._resume(path, ids, spans, lookback_days, kwargs)
        else:
            fresh = self._pandas(ids, kwargs)
        if fresh.empty:
            # Nothing fetched adds nothing: leave the file as it is (and do
            # not create a header-only file on a first run).
            if read_existing(path, fresh, ["value"]).empty:
                _log.info("No data fetched; %s not written", path)
            else:
                _log.info("%s is already up to date", path)
            return fresh
        dates = ["date", "date_local"] if "date_local" in fresh.columns else ["date"]
        result = update_frame(
            path,
            fresh,
            _KEYS,
            value_cols=["value"],
            number_cols=["value"],
            date_cols=dates,
            numeric_cols=["filter"],
        )
        if result.created:
            _log.info("Created %s with %d rows", path, result.rows)
        elif not result.written:
            _log.info("%s is already up to date", path)
        else:
            _log.info(
                "Upserted %d new/revised rows into %s (%d rows total)",
                len(result.changes),
                path,
                result.rows,
            )
        return result.changes
