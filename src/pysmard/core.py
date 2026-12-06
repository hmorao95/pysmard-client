"""
Client and helpers for SMARD, the electricity market data of the Bundesnetzagentur.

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

The module also defines a small :class:`_Cli` facade that `python-fire
<https://github.com/google/python-fire>`_ turns into a command-line interface.

Data source (no key):
    https://www.smard.de

Example:
    >>> from pysmard import SMARD
    >>> smard = SMARD()
    >>> smard.get_data(4068, "DE", "hour", start="2026-11-01", end="2026-11-07")
    >>> smard.latest("Wind onshore")

Command line:
    smard data 4068,4067 --start 2026-11-01 --end 2026-11-07 --out solar_wind.csv
    smard filters --query wind
"""

from __future__ import annotations

import datetime as dt  # Dates passed as start/end, and the current time.
import re  # Splits filter lists and reads date-only bounds.
from collections.abc import Iterable  # Tells one filter from several.
from pathlib import Path  # Paths of the files written.
from typing import TYPE_CHECKING, Any, Literal, cast, overload

import pandas as pd  # The tabular data type returned throughout.
import requests  # HTTP client for smard.de.

# Shared plumbing of the wrappers (logging, throttle, retries, CLI, frames).
from wrapkit.cli import as_text, resolve_out, run, set_parse_fns
from wrapkit.frames import as_polars as _to_polars
from wrapkit.frames import empty_tidy, tidy_frame
from wrapkit.http import RateLimit, RetryPolicy, Throttle, get_with_retries, user_agent
from wrapkit.incremental import read_existing, select_new, upsert
from wrapkit.io import write_frame
from wrapkit.log import configure_logging, package_logger

from pysmard.filters import FILTERS, Filter, fold

if TYPE_CHECKING:
    # Imported only for type checking; these names are used purely in annotations.
    from collections.abc import Mapping

    # polars is an optional extra, imported lazily at runtime (as_polars).
    import polars as pl

__all__ = [
    "BASE_URL",
    "FILTERS",
    "REGIONS",
    "RESOLUTIONS",
    "SMARD",
    "SMARD_LIMIT",
    "TIMEZONE",
    "Filter",
    "SMARDError",
    "filter_id",
    "filters",
    "find_filters",
    "main",
]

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

#: The time zone of SMARD's charts (and of its day, week, month and year).
TIMEZONE = "Europe/Berlin"

#: Resolutions SMARD serves, finest first.
RESOLUTIONS = ("quarterhour", "hour", "day", "week", "month", "year")

#: Regions SMARD serves: countries, control areas and market areas.
REGIONS: dict[str, str] = {
    "DE": "Germany",
    "AT": "Austria",
    "LU": "Luxembourg",
    "DE-LU": "Market area DE/LU (from 2018-10-01)",
    "DE-AT-LU": "Market area DE/AT/LU (until 2018-09-30)",
    "50Hertz": "Control area 50Hertz (DE)",
    "Amprion": "Control area Amprion (DE)",
    "TenneT": "Control area TenneT (DE)",
    "TransnetBW": "Control area TransnetBW (DE)",
    "APG": "Control area APG (AT)",
    "Creos": "Control area Creos (LU)",
}

# Where SMARD states its terms, including the open status of price data.
_TERMS_URL = "https://www.smard.de/home/datennutzung"

_USER_AGENT = user_agent(
    "pysmard-client", "0.1", "https://github.com/hmorao95/pysmard-client"
)

_HTTP_NOT_FOUND = 404

# A chart value is a pair: [milliseconds, value or null].
_PAIR = 2
_HTTP_ERROR = 400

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

# A bound given as a year, a month or a day only: an end then means the end
# of that period.
_YEAR_ONLY = re.compile(r"^\d{4}$")
_MONTH_ONLY = re.compile(r"^\d{4}-\d{1,2}$")
_DAY_ONLY = re.compile(r"^\d{4}-\d{1,2}-\d{1,2}$")

_log = package_logger(_PACKAGE)

# Marks the handlers the CLI installs, so a second call replaces them.
_CLI_HANDLER_FLAG = "_pysmard_cli_handler"


class SMARDError(RuntimeError):
    """An error answer from SMARD (no data for a combination, a bad answer)."""


# --------------------------------------------------------------------------- #
# Filters
# --------------------------------------------------------------------------- #
_CATEGORIES = (
    "generation",
    "consumption",
    "generation_forecast",
    "consumption_forecast",
    "price",
)


def find_filters(query: str = "", category: str | None = None) -> list[Filter]:
    """
    Look filters up by part of their English or German name, or by id.

    Matching ignores case and accents (``osterreich`` finds ``Österreich``).

    Args:
        query (str): Text to look for; ``""`` for all.
        category (str | None): Keep one category only: ``generation``,
            ``consumption``, ``generation_forecast``,
            ``consumption_forecast`` or ``price``.

    Returns:
        list[Filter]: The matches, in table order.

    Raises:
        ValueError: If ``category`` is not one of the above.
    """
    if category is not None and category not in _CATEGORIES:
        msg = f"Unknown category {category!r}; use one of {', '.join(_CATEGORIES)}."
        raise ValueError(msg)
    needle = fold(str(query).strip())
    return [
        f
        for f in FILTERS.values()
        if (category is None or f.category == category)
        and (needle in fold(f.name) or needle in fold(f.name_de) or needle == str(f.id))
    ]


def filter_id(name: object) -> int:
    """
    Return the id of a filter given by id, or by English or German name.

    A name matches exactly (ignoring case and accents) or, failing that, as
    the only filter whose name contains it.

    Args:
        name (object): An id (``4068``, ``"4068"``) or a name
            (``"Photovoltaics"``, ``"Photovoltaik"``, ``"wind onshore"``).

    Returns:
        int: The id. An integer id not in :data:`FILTERS` is returned as is.

    Raises:
        ValueError: If the name matches no filter, or several.
    """
    if isinstance(name, int) and not isinstance(name, bool):
        return name
    text = str(name).strip()
    if text.isdigit():
        return int(text)
    needle = fold(text)
    exact = [
        f
        for f in FILTERS.values()
        if needle in {fold(f.name), fold(f.name_de), fold(f.name_de.split(": ", 1)[-1])}
    ]
    if len(exact) == 1:
        return exact[0].id
    found = exact or find_filters(text)
    if len(found) == 1:
        return found[0].id
    if not found:
        msg = f"No SMARD filter is called {text!r}; see pysmard.filters() or `smard filters`."
        raise ValueError(msg)
    names = "; ".join(f"{f.id} {f.name}" for f in found)
    msg = f"{text!r} matches several SMARD filters ({names}); give the id."
    raise ValueError(msg)


def filters(category: str | None = None, query: str = "") -> pd.DataFrame:
    """
    Return the filter table, optionally one category or a name search only.

    Args:
        category (str | None): Keep one category only (see
            :func:`find_filters`).
        query (str): Keep the filters whose name contains this text.

    Returns:
        pd.DataFrame: ``filter``, ``name``, ``name_de``, ``category`` and
        ``unit``, one row per filter.
    """
    rows = [
        {
            "filter": f.id,
            "name": f.name,
            "name_de": f.name_de,
            "category": f.category,
            "unit": f.unit,
        }
        for f in find_filters(query, category)
    ]
    frame = pd.DataFrame(
        rows, columns=["filter", "name", "name_de", "category", "unit"]
    )
    frame["filter"] = frame["filter"].astype("Int64")
    for col in ("name", "name_de", "category", "unit"):
        frame[col] = frame[col].astype("string")
    return frame


def _filter_ids(values: object) -> list[int]:
    """
    Parse filters: one id or name, a ``,``/``;``-separated string, or a list.

    Duplicates are dropped, keeping the first.

    Args:
        values (object): The argument.

    Returns:
        list[int]: The distinct ids in order.

    Raises:
        ValueError: If no filter is given, or one cannot be resolved.
    """
    if isinstance(values, str):
        items: Iterable[object] = re.split(r"[,;]", values)
    elif isinstance(values, Iterable):
        items = values
    else:
        items = [values]
    given = [v for v in items if str(v).strip()]
    if not given:
        msg = "No SMARD filter given."
        raise ValueError(msg)
    ids = list(dict.fromkeys(filter_id(v) for v in given))
    bad = [i for i in ids if i <= 0]
    if bad:
        msg = f"SMARD filter ids are positive integers, got {bad!r}."
        raise ValueError(msg)
    return ids


# --------------------------------------------------------------------------- #
# Argument parsing
# --------------------------------------------------------------------------- #
def _region(value: object) -> str:
    """
    Check a region code, accepting any capitalisation.

    Args:
        value (object): Such as ``"DE"``, ``"de-lu"`` or ``"tennet"``.

    Returns:
        str: The code as SMARD spells it.

    Raises:
        ValueError: If SMARD has no such region.
    """
    text = str(value).strip()
    for code in REGIONS:
        if code.casefold() == text.casefold():
            return code
    msg = f"Unknown SMARD region {text!r}; use one of {', '.join(REGIONS)}."
    raise ValueError(msg)


def _resolution(value: object) -> str:
    """
    Check a resolution.

    Args:
        value (object): Such as ``"hour"``; ``"quarter-hour"`` and
            ``"15min"`` mean ``quarterhour``.

    Returns:
        str: The resolution as SMARD spells it.

    Raises:
        ValueError: If SMARD has no such resolution.
    """
    text = str(value).strip().lower().replace("-", "").replace("_", "")
    text = {"15min": "quarterhour", "hourly": "hour", "daily": "day"}.get(text, text)
    if text not in RESOLUTIONS:
        msg = (
            f"Unknown SMARD resolution {value!r}; use one of {', '.join(RESOLUTIONS)}."
        )
        raise ValueError(msg)
    return text


def _bound(value: object, *, end: bool) -> pd.Timestamp:
    """
    Read a start or end into a UTC timestamp.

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
    Turn a timestamp into SMARD's milliseconds since 1970 (UTC).

    Args:
        stamp (pd.Timestamp): A zone-aware timestamp.

    Returns:
        int: The milliseconds, rounded down.
    """
    return int(stamp.value // 1_000_000)


def _chunks_for(index: list[int], start: int | None, end: int | None) -> list[int]:
    """
    Pick the chunks that cover a range.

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


# --------------------------------------------------------------------------- #
# Answer parsing
# --------------------------------------------------------------------------- #
def _empty() -> pd.DataFrame:
    """
    Return an empty long frame with the right columns and dtypes.

    Returns:
        pd.DataFrame: No rows.
    """
    return _typed(pd.DataFrame(columns=_COLUMNS))


def _typed(frame: pd.DataFrame) -> pd.DataFrame:
    """
    Give a long frame its dtypes and row order.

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
    Return the English name and unit of a filter id.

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
    Turn one chart chunk into rows.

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
    Turn the ``series`` of a quarter-hour table chunk into rows.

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
    Put a long frame into the tidy shape shared with the sibling wrappers.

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
    Apply the output options.

    Args:
        frame (pd.DataFrame): From :func:`_typed`.
        tidy (bool): Return the tidy shape.
        as_polars (bool): Return a polars DataFrame.

    Returns:
        pd.DataFrame | pl.DataFrame: The result.
    """
    out = _to_tidy(frame) if tidy else frame
    return _to_polars(out, "pysmard-client") if as_polars else out


def _last_date(path: Path) -> pd.Timestamp | None:
    """
    Return the last stored date of the series that lags most in a CSV.

    Args:
        path (Path): The CSV.

    Returns:
        pd.Timestamp | None: The earliest of the series' last dates (UTC), or
        ``None`` for a missing or empty file.

    Raises:
        ValueError: If the file has no ``filter`` and ``date`` columns.
    """
    if not path.exists() or not path.stat().st_size:
        return None
    header = pd.read_csv(path, nrows=0).columns
    if not {"filter", "date"} <= set(header):
        msg = f"{path} has no 'filter' and 'date' columns; is it a SMARD extract?"
        raise ValueError(msg)
    stored = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    stored = stored.dropna(subset=["filter", "date"])
    if stored.empty:
        return None
    dates = pd.to_datetime(stored["date"], format="ISO8601", utc=True)
    groups = [stored[c] for c in ("filter", "region", "resolution") if c in stored]
    return dates.groupby(groups).max().min()


# --------------------------------------------------------------------------- #
# Client
# --------------------------------------------------------------------------- #
class SMARD:
    """
    Client for the SMARD chart data of the Bundesnetzagentur.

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
    """

    def __init__(
        self,
        timeout: float = 60.0,
        requests_per_second: float | None = None,
        max_retries: int = 3,
        session: requests.Session | None = None,
    ) -> None:
        """
        Set up the client; no request is sent.

        Args:
            timeout (float): Seconds to wait for an answer.
            requests_per_second (float | None): Request rate, at most the
                limit's; ``None`` for the limit's rate.
            max_retries (int): Retries for 429 and 5xx answers and dropped
                connections.
            session (requests.Session | None): Optional pre-built HTTP session.
        """
        self.timeout = timeout
        self._policy = RetryPolicy(max_retries=max_retries)
        if session is None:
            session = requests.Session()
            session.headers["User-Agent"] = _USER_AGENT
        self.session = session
        self.limit = SMARD_LIMIT
        self._throttle = Throttle(
            requests_per_second, _log, limit=SMARD_LIMIT, key=_HOST
        )
        # Chunk starts (ms) by (filter, region, resolution), in memory only.
        self._index: dict[tuple[int, str, str], list[int]] = {}
        self._price_noted = False

    def __repr__(self) -> str:
        """
        Describe the client.

        Returns:
            str: ``SMARD(timeout=...)``.
        """
        return f"SMARD(timeout={self.timeout!r})"

    def clear(self) -> None:
        """Forget the chunk indexes this client has read."""
        self._index.clear()

    # ------------------------------------------------------------------ #
    # HTTP
    # ------------------------------------------------------------------ #
    def _get(self, path: str, what: str) -> dict[str, Any]:
        """
        GET one JSON file below :data:`BASE_URL`, retrying transient failures.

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
        resp = get_with_retries(
            self.session,
            f"{BASE_URL}{path}",
            policy=self._policy,
            throttle=self._throttle,
            logger=_log,
            label=what,
            timeout=self.timeout,
        )
        if resp.status_code == _HTTP_NOT_FOUND:
            msg = f"SMARD has no data for {what} (HTTP 404: {BASE_URL}{path})."
            raise SMARDError(msg)
        if resp.status_code >= _HTTP_ERROR:
            msg = f"SMARD: HTTP {resp.status_code} for {what}: {resp.text.strip()[:200]!r}"
            raise SMARDError(msg)
        try:
            payload = resp.json()
        except ValueError as exc:
            msg = f"SMARD answered something that is not JSON for {what}: {resp.text.strip()[:120]!r}"
            raise SMARDError(msg) from exc
        if not isinstance(payload, dict):
            msg = f"SMARD: unexpected answer for {what}: {str(payload)[:200]!r}"
            raise SMARDError(msg)
        return payload

    def _index_ms(self, fid: int, region: str, resolution: str) -> list[int]:
        """
        Return the chunk starts of a series, reading the index once per client.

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
        Fetch one chart chunk as rows.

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
        Warn once per client that SMARD's price data have an open licence.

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
        List the chunks of a series: the UTC start of each.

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
        Fetch the chunks covering a range, for every filter asked for.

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
        Fetch the values of one or more series over a range of dates.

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
            start (object): First instant: a date, datetime or string; a time
                without a zone is Europe/Berlin time. ``None``: only the chunk
                holding ``end`` (the latest chunk without ``end``).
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
        Return the latest published value of each series.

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
        Read one chunk of SMARD's quarter-hour table data.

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
        Return the filter table (see :func:`filters`); no request is sent.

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
        Return the id of a filter given by id or name (see :func:`filter_id`).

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
        Fetch values as a pandas frame, for the writers and updates.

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
        Fetch values and write them to a file.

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
        Fetch values and write them to a CSV file (dates in ISO 8601 with offset).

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
        Fetch values and write them to an Excel workbook.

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
        Fetch values and write them to a Parquet file.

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
        Fetch values and write them to a JSON file (one record per row).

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
        Fetch only the values missing from an already-extracted set.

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
        """
        fresh = self._pandas(filter, kwargs)
        prior = read_existing(existing, fresh, ["value"])
        new = select_new(
            fresh,
            prior,
            _KEYS,
            ["value"],
            include_revisions=include_revisions,
        )
        _log.info("%d new/revised values versus the existing extract", len(new))
        return new

    def update_csv(
        self,
        path: str | Path,
        filter: object,
        lookback_days: int = 7,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """
        Incrementally update a CSV with new and revised values.

        On the first run the whole range is written (from ``start``, or the
        latest chunk). Later runs re-fetch from ``lookback_days`` days before
        the last stored date of the series that lags most (SMARD revises
        recent values as better data arrive), so a weekly run of hourly data
        is one or two chunk requests per series. New rows are appended,
        changed values overwrite stale ones, and stored history is kept. Use
        the same filters and options on every run.

        Args:
            path (str | Path): CSV to create or update in place.
            filter (object): Filter ids or names.
            lookback_days (int): Days re-fetched before the last stored date.
            **kwargs (Any): Further :meth:`get_data` arguments (``region``,
                ``resolution``, ``start``, ``end``, ``tidy``, ...). An
                explicit ``start`` overrides the look-back.

        Returns:
            pd.DataFrame: The rows newly added or revised; empty when the file
            was already up to date.
        """
        path = Path(path)
        options = dict(kwargs)
        if options.get("start") is None and (last := _last_date(path)) is not None:
            options["start"] = last - pd.Timedelta(days=max(0, int(lookback_days)))
        fresh = self._pandas(filter, options)
        keys = list(_KEYS)
        prior = read_existing(path, fresh, ["value"])
        if prior.empty:
            if fresh.empty:
                _log.info("No data fetched; %s not written", path)
                return fresh
            write_frame(fresh, path, "csv")
            _log.info("Created %s with %d rows", path, len(fresh))
            return fresh
        delta = select_new(fresh, prior, keys, ["value"])
        if delta.empty:
            _log.info("%s is already up to date", path)
            return delta
        dates = ("date", "date_local") if "date_local" in fresh.columns else ("date",)
        combined = upsert(
            prior, fresh, keys, keys, date_cols=dates, numeric_cols=["filter"]
        )
        write_frame(combined, path, "csv")
        _log.info(
            "Upserted %d new/revised rows into %s (%d rows total)",
            len(delta),
            path,
            len(combined),
        )
        return delta


# --------------------------------------------------------------------------- #
# Command line
# --------------------------------------------------------------------------- #
# CLI arguments kept as typed: python-fire would read ``4068,4067`` as a tuple
# and ``2026-11-30`` as text but ``2026`` as a number.
_RAW_TEXT_ARGS = ("filter", "region", "start", "end", "query", "timestamp")

# Bare boolean flags pinned to True by main(), so ``--tidy`` works anywhere.
_BOOL_FLAGS = ("tidy", "keep_missing")


class _Cli:
    """
    Command-line facade over :class:`SMARD`, exposed through python-fire.

    Each method becomes a subcommand. Tables are returned as text; with
    ``--out`` the result is written instead (the suffix picks CSV, Excel,
    Parquet or JSON) and a bare filename goes into ``outputs/``. Several
    filters are separated by ``,``.
    """

    def __init__(self, log_level: str = "WARNING", log_file: str | None = None) -> None:
        """
        Set up CLI logging and a default :class:`SMARD` client.

        Tests replace ``SMARD`` with a client fed by a fake session.

        Args:
            log_level (str): Console log threshold: ``DEBUG``, ``INFO``,
                ``WARNING`` (default) or ``ERROR``; logs go to stderr.
            log_file (str | None): Append a full DEBUG log to this file; a
                bare filename is written into ``outputs/``.
        """
        configure_logging(
            _log,
            log_level,
            resolve_out(log_file) if log_file else None,
            flag=_CLI_HANDLER_FLAG,
        )
        self._smard = SMARD()

    @staticmethod
    def _show(frame: pd.DataFrame, out: str | None) -> str:
        """
        Render a frame as text, or write it to ``out``.

        Args:
            frame (pd.DataFrame): The result.
            out (str | None): Destination; the suffix picks the format.

        Returns:
            str: The table, or a status line naming the file written.
        """
        if out:
            written = write_frame(frame, resolve_out(out))
            return f"Wrote {len(frame):,} rows -> {written}"
        return frame.to_string(index=False)

    def data(
        self,
        filter: str,
        region: str = "DE",
        resolution: str = "hour",
        start: str | None = None,
        end: str | None = None,
        keep_missing: bool = False,  # ruff: ignore[boolean-type-hint-positional-argument, boolean-default-value-positional-argument] - a Fire flag
        tidy: bool = False,  # ruff: ignore[boolean-type-hint-positional-argument, boolean-default-value-positional-argument] - a Fire flag
        out: str | None = None,
    ) -> str:
        """
        Fetch the values of one or more series.

        Args:
            filter (str): Filter ids or names, separated by ``,``.
            region (str): Region code.
            resolution (str): Resolution.
            start (str | None): First instant; the latest chunk by default.
            end (str | None): Last instant (a date alone: its whole day).
            keep_missing (bool): Keep intervals without a value.
            tidy (bool): Return the tidy long shape.
            out (str | None): Write to this file instead.

        Returns:
            str: The table or a status line.
        """
        frame = self._smard.get_data(
            filter,
            region,
            resolution,
            as_text(start),
            as_text(end),
            keep_missing=keep_missing,
            tidy=tidy,
        )
        return self._show(frame, out)

    def latest(
        self,
        filter: str,
        region: str = "DE",
        resolution: str = "hour",
        tidy: bool = False,  # ruff: ignore[boolean-type-hint-positional-argument, boolean-default-value-positional-argument] - a Fire flag
        out: str | None = None,
    ) -> str:
        """
        Show the latest published value of each series.

        Args:
            filter (str): Filter ids or names, separated by ``,``.
            region (str): Region code.
            resolution (str): Resolution.
            tidy (bool): Return the tidy long shape.
            out (str | None): Write to this file instead.

        Returns:
            str: The table or a status line.
        """
        frame = self._smard.latest(filter, region, resolution, tidy=tidy)
        return self._show(frame, out)

    def filters(
        self,
        category: str | None = None,
        query: str = "",
        out: str | None = None,
    ) -> str:
        """
        List the known filters (no request is sent).

        Args:
            category (str | None): ``generation``, ``consumption``,
                ``generation_forecast``, ``consumption_forecast`` or
                ``price``.
            query (str): Keep the filters whose name contains this text.
            out (str | None): Write to this file instead.

        Returns:
            str: The table or a status line.
        """
        return self._show(filters(category, query), out)

    def index(self, filter: str, region: str = "DE", resolution: str = "hour") -> str:
        """
        List the chunks of a series (their UTC starts).

        Args:
            filter (str): One filter id or name.
            region (str): Region code.
            resolution (str): Resolution.

        Returns:
            str: One chunk start per line, oldest first.
        """
        stamps = self._smard.index(filter, region, resolution)
        return "\n".join(s.isoformat() for s in stamps)

    def table(
        self,
        filter: str,
        region: str = "DE",
        timestamp: str | None = None,
        out: str | None = None,
    ) -> str:
        """
        Show one chunk of quarter-hour table data.

        Args:
            filter (str): One filter id or name.
            region (str): Region code.
            timestamp (str | None): A chunk start in milliseconds, or a date
                inside the week; the latest chunk by default.
            out (str | None): Write to this file instead.

        Returns:
            str: The table or a status line.
        """
        when: object = timestamp
        if timestamp is not None and str(timestamp).strip().isdigit():
            when = int(str(timestamp).strip())
        return self._show(self._smard.table_data(filter, region, when), out)

    def update_csv(
        self,
        path: str,
        filter: str,
        region: str = "DE",
        resolution: str = "hour",
        start: str | None = None,
        lookback_days: int = 7,
        tidy: bool = False,  # ruff: ignore[boolean-type-hint-positional-argument, boolean-default-value-positional-argument] - a Fire flag
    ) -> str:
        """
        Incrementally update a CSV and report the row count.

        Args:
            path (str): CSV to create or update; a bare name goes to ``outputs/``.
            filter (str): Filter ids or names, separated by ``,``.
            region (str): Region code.
            resolution (str): Resolution.
            start (str | None): First instant on the initial run.
            lookback_days (int): Days re-fetched on later runs.
            tidy (bool): Keep the CSV in the tidy long shape.

        Returns:
            str: A status line with the number of rows added or revised.
        """
        path = resolve_out(path)
        kwargs: dict[str, Any] = {
            "region": region,
            "resolution": resolution,
            "tidy": tidy,
        }
        if start and not Path(path).exists():
            kwargs["start"] = as_text(start)
        changed = self._smard.update_csv(
            path, filter, lookback_days=lookback_days, **kwargs
        )
        return f"Wrote {len(changed):,} new/revised rows -> {path}"


# Fire stores parse functions on the methods themselves; registering them here
# means fire.Fire(_Cli, ...) behaves the same in tests as through main().
set_parse_fns(_Cli, dict.fromkeys(_RAW_TEXT_ARGS, str))


def main() -> None:
    """
    Run the Fire-generated command-line interface.

    An expected error (unknown filter, region or resolution, a bad date, no
    data for a combination, SMARD error, HTTP failure) prints a concise
    ``Error: ...`` message on stderr and exits with code 1; the traceback
    goes to the log.
    """
    run(
        _Cli,
        name="smard",
        logger=_log,
        expected=(ValueError, RuntimeError, requests.RequestException),
        bool_flags=_BOOL_FLAGS,
    )


if __name__ == "__main__":
    main()
