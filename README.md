# pysmard-client
*This project is independent and not affiliated with or endorsed by the Bundesnetzagentur.*
*It was built to make research data extraction from SMARD less burdensome and more reproducible: every request is rate-limited and logged.*

[![CI](https://github.com/hmorao95/pysmard-client/actions/workflows/ci.yml/badge.svg)](https://github.com/hmorao95/pysmard-client/actions/workflows/ci.yml)
[![Docs](https://github.com/hmorao95/pysmard-client/actions/workflows/docs.yml/badge.svg)](https://github.com/hmorao95/pysmard-client/actions/workflows/docs.yml)
[![PyPI](https://img.shields.io/pypi/v/pysmard-client.svg)](https://pypi.org/project/pysmard-client/)
[![GitHub release](https://img.shields.io/github/v/release/hmorao95/pysmard-client)](https://github.com/hmorao95/pysmard-client/releases)
[![Downloads](https://static.pepy.tech/badge/pysmard-client/month)](https://pepy.tech/projects/pysmard-client)
[![Python](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://img.shields.io/badge/mypy-checked-2a6db2.svg)](https://mypy-lang.org/)
[![zizmor](https://img.shields.io/badge/%F0%9F%8C%88-zizmor-white?labelColor=white)](https://zizmor.sh/)
![Keep a Changelog](https://img.shields.io/badge/changelog-Keep%20a%20Changelog-orange.svg)
![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)

A small, typed Python wrapper for [SMARD](https://www.smard.de), the
electricity market data platform of the Bundesnetzagentur: electricity
generation by source, consumption, generation and load forecasts, and
day-ahead market prices for Germany, Austria and Luxembourg, by country,
control area or market area, from quarter-hours to years.

SMARD has no documented API. Its charts read static JSON files: an index of
data chunks per series, then one file per chunk (a week of hourly data, a
year of daily data), with millisecond timestamps and series known only by
numeric "filter" ids. This wrapper handles that for you:

- Fetches any date range: reads the chunk index once per client and requests
  only the chunks that cover the range.
- Returns one row per interval with a UTC `date` and the same instant in
  Europe/Berlin time, the filter id and its name, region, resolution, value
  and unit (`MWh` or `EUR/MWh`).
- Ships a table of the filter ids with English and German names, checked
  against the community spec and the live service; look ids up by name.
- Gives the latest value of a series, the chunk list and the quarter-hour
  table files.
- Writes CSV, Excel, Parquet or JSON, and keeps a CSV current with new and
  revised rows (`update_csv`).
- Returns the tidy long shape shared with its sibling wrappers, and polars
  frames on request. Throttles requests to one a second, retries server
  errors, and keeps no copy of answers on disk.

## Quickstart

No key is needed. Install from PyPI (Python 3.12 or newer):

```bash
pip install pysmard-client      # or: uv add pysmard-client
```

For polars output, install the optional extra:
`pip install "pysmard-client[polars]"` (or `uv add "pysmard-client[polars]"`).
The import name is `pysmard` and the console script `smard`.

To work on the code instead, you need [git](https://git-scm.com/downloads) and
[uv](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/hmorao95/pysmard-client.git
cd pysmard-client
uv sync
```

Then, in a uv project or a clone (after `pip install`, drop the `uv run`):

```bash
# Photovoltaic and onshore wind generation in Germany, one week, hourly
uv run smard data "Photovoltaics,Wind onshore" --start 2026-11-23 --end 2026-11-29 --out solar_wind.csv

# Which ids are there?
uv run smard filters --query wind
```

A bare output filename is written into an `outputs/` folder in the current
directory. Pass a path with a directory to write elsewhere.

## Usage from Python

```python
from pysmard import SMARD, filter_id, filters

smard = SMARD()

# Hourly photovoltaic generation in Germany, November 2026
pv = smard.get_data(4068, "DE", "hour", start="2026-11-01", end="2026-11-30")

# Names work too (English or German), and several filters at once
mix = smard.get_data("Lignite,Erdgas,Wind onshore", start="2026-11-01", end="2026-11")

# Daily grid load of the TenneT control area in 2025
load = smard.get_data("Total (grid load)", "TenneT", "day", start="2025", end="2025")

# Tidy long shape, polars
tidy = smard.get_data(410, start="2026-11-01", tidy=True)
pl_frame = smard.get_data(410, start="2026-11-01", as_polars=True)

# The latest value of each series
smard.latest("4068,4067")

# The filter table and lookups (no request)
filters("generation")
filters(query="prognos")
filter_id("Photovoltaics")  # 4068

# The chunks of a series, and one quarter-hour table chunk
smard.index(4068, "DE", "quarterhour")
smard.table_data(1225, "DE", timestamp="2022-03-23")
```

`get_data()` returns one row per interval:

| column | meaning |
|---|---|
| `date` | start of the interval, UTC (`datetime64[ns, UTC]`) |
| `date_local` | the same instant in Europe/Berlin time |
| `filter` | the SMARD filter id (`Int64`) |
| `filter_name` | its English name (missing for an id not in the table) |
| `region` | the region code (`DE`, `TenneT`, ...) |
| `resolution` | `quarterhour`, `hour`, `day`, `week`, `month` or `year` |
| `value` | the value |
| `unit` | `MWh` (energy in the interval) or `EUR/MWh` (prices) |

### Dates and time zones

SMARD's timestamps mark the **start** of each interval. `date` is UTC, which
keeps every interval unique across the autumn clock change (25 October 2026
has 25 hours, two of them at 02:00 local); `date_local` is the same instant
in Europe/Berlin time, the zone SMARD's days, weeks, months and years follow
(a daily value starts at local midnight, so its `date` is 22:00 or 23:00 UTC
the day before). The tidy shape keeps only the UTC `date`.

`start` and `end` take dates, datetimes or text: a day as `2026-11-30` or
`20261130`, a month as `2026-11`, a year as `2026` (a number works too), a time
as `2026-11-30T12:00`. Any other spelling, such as `30.11.2026`, `01/11/2026`
or `2026-Q2`, raises `ValueError`. A time without a zone is read as
Europe/Berlin time. `end` is included, and an end given as a day, month or year
alone covers all of it: `end="2026-11-30"` runs to 23:59 that day, `end="2026"`
to the end of the year. A `datetime` or a pandas `Timestamp` is an instant, so
midnight ends the range at midnight; pass a `date` or text for the whole day.
Without `start`, only the chunk holding `end` is read (the latest chunk when
`end` is missing too): the latest week of hourly data, the latest year of daily
data.

The latest chunk runs into the future with `null` values. Rows without a
value are dropped; `keep_missing=True` keeps them (with a missing `value`).

### Filters

`pysmard.FILTERS` maps each id to its English name, German name (as SMARD
labels it), category and unit. `filters()` shows it as a table;
`find_filters(text, category)` searches the names (case and accents ignored)
and `filter_id(name)` gives one id (an exact name, or a text only one name
contains). A text that several names contain, such as `Photovoltaik` or
`Onshore`, raises `ValueError` and lists them. `Netzlast` is the measured grid
load (`410`); its forecast (`411`) is `Forecast grid load`, in German
`Prognostizierter Stromverbrauch: Netzlast`. Any other integer id can be fetched
too; it has no name or unit.

Forecasts have full names that say so: `Forecast generation: wind onshore`,
`Prognostizierte Erzeugung: Onshore`. One shorter text gives a forecast all the
same: `Wind und Photovoltaik` or `wind and photovoltaics` is `5097`, since the
table has no measured series of that name. The client then logs a warning (the
command line shows it, a script only once logging is set up); for measured
generation, ask for `1225,4067,4068` and add them up.

| category | ids |
|---|---|
| generation | 1223 lignite, 1224 nuclear, 1225 wind offshore, 1226 hydropower, 1227 other conventional, 1228 other renewables, 4066 biomass, 4067 wind onshore, 4068 photovoltaics, 4069 hard coal, 4070 pumped storage, 4071 natural gas |
| consumption | 410 total (grid load), 4359 residual load, 4387 pumped storage consumption |
| consumption_forecast | 411 grid load |
| generation_forecast | 122 total, 3791 wind offshore, 123 wind onshore, 125 photovoltaics, 715 other, 5097 wind and photovoltaics |
| price | 4169 Germany/Luxembourg, 5078 neighbours of DE/LU, 4996 Belgium, 4997 Norway 2, 4170 Austria, 252 Denmark 1, 253 Denmark 2, 254 France, 255 Italy (North), 256 Netherlands, 257 Poland, 258 Sweden 4, 259 Switzerland, 260 Slovenia, 261 Czechia, 262 Hungary |

SMARD publishes no list of ids. The table follows the community
[OpenAPI description](https://github.com/bundesAPI/smard-api) (read 5
December 2026), checked against the live service the same day. Where they
disagree, the service wins:

- The spec's text gives `125` for the photovoltaics forecast, its enum `126`.
  `125` is the forecast (it tracks measured photovoltaics, `4068`); `126`
  answers large negative numbers and is left out.
- The spec calls both `257` and `258` "Polen". `258` is Sweden 4: its prices
  follow Denmark 2 almost exactly, and other SMARD clients label it so.
- `411`, the grid-load forecast, is not in the spec.

Not every filter exists for every region and resolution: SMARD answers 404,
and the client raises `SMARDError` ("SMARD has no data for ..."). Price
series answered under `DE`, `AT`, `DE-LU` and `DE-AT-LU` alike when checked
on 5 December 2026; the DE/LU price (`4169`) starts in October 2018, when
that market area began.

Regions: `DE`, `AT`, `LU`, the market areas `DE-LU` (from 2018-10-01) and
`DE-AT-LU` (until 2018-09-30), and the control areas `50Hertz`, `Amprion`,
`TenneT`, `TransnetBW` (Germany), `APG` (Austria) and `Creos` (Luxembourg).

### Files and incremental updates

```python
smard.to_csv("pv.csv", 4068, start="2026-01-01")  # also to_excel, to_parquet, to_json

# Create on the first run, then add new rows and revisions
smard.update_csv("generation.csv", "4068,4067", start="2026-01-01")
smard.update_csv("generation.csv", "4068,4067")  # later runs

# Just the new and revised rows, against a frame or a CSV
smard.new_observations("generation.csv", "4068,4067", start="2026-11-01")
```

Later runs of `update_csv` re-fetch from seven days (`lookback_days`) before
the last stored value of the series that lags most, since SMARD revises
recent values as better data arrive; for hourly data that is one or two
chunks per series. In a file of forecasts only, which run ahead of today, the
days count from today. A filter, region or resolution that the file does not
hold yet is fetched from the first date in the file, so that it covers the same
range. No update reaches further back than that date; pass `start` for an
earlier one.

Rows are matched on filter, region, resolution and `date` (UTC); a changed
value counts as a revision. The update is wrapkit's `update_frame`, so the file
is sorted by the key and has the same bytes on every run. Use the same options
on every run, and keep asking for every filter that should stay current: a
filter left out is not updated. A file with other columns (the tidy shape
against the default one) raises `wrapkit.incremental.SchemaChangeError` instead
of mixing rows. A file that holds the forecast grid load (`411`) and not the
measured one (`410`) raises `ValueError` when the measured load alone is asked
for: up to version 0.1.0 the name `Netzlast` gave the forecast.

CSV dates are ISO 8601 with their offset; Excel has no time zones, so `date` is
written as UTC wall time and `date_local` as Berlin wall time.

## Downloads and memory

Nothing is stored on disk except what you write: every call goes to SMARD.
One client keeps the chunk index of each series it has read in memory, so a
second range of the same series costs only its chunks. A new chunk appears
each week; in a long-running process make a new client or call
`smard.clear()` to see it.

## Request limits

SMARD publishes no request limit and no API terms, and
`https://www.smard.de/robots.txt` answers 404 (checked 5 December 2026).
Following wrapkit's rule for that case, the client keeps to a conservative
**one request a second**, `pysmard.SMARD_LIMIT`:

```python
RateLimit(
    requests_per_second=1,
    source="no published limit; smard.de publishes no API terms or robots.txt (checked 2026-12-05); conservative choice",
)
```

Every request, retries included, waits on one throttle (key `www.smard.de`)
shared by every client in the process. A week of hourly data for one series
is two requests the first time (index and chunk); a year is about 54, so
about a minute. To go slower:

```python
SMARD(requests_per_second=0.5)  # one request every two seconds
```

`None` (the default) or `0` means one a second; a faster rate raises
`wrapkit.http.RateLimitError`. There is no daily quota. Answers 429, 500,
502, 503 and 504 and dropped connections are retried with backoff; a numeric
`Retry-After` on a 429 or 503 is waited out in full up to 120 s.

## Command line

```bash
uv run smard data 4068 --start 2026-11-23 --end 2026-11-29
uv run smard data "Photovoltaics,Wind onshore" --region TenneT --start 2026-11-01 --tidy --out pv_wind.parquet
uv run smard data 410 --resolution day --start 2025 --end 2025
uv run smard latest 4068,4067
uv run smard filters --category price
uv run smard filters --query prognos
uv run smard index 4068 --resolution quarterhour
uv run smard table 1225 --timestamp 2022-03-23
uv run smard update-csv generation.csv 4068,4067 --start 2026-01-01
```

Several filters are separated by `,` (quote names with spaces). `--out`
picks the format from the suffix (`.csv`, `.xlsx`, `.parquet`, `.json`). An
expected error (unknown filter, region or resolution, a bad date, no data
for a combination, SMARD error, HTTP failure) prints `Error: ...` and exits
with code 1.

## Logging

As a library the package only emits records on the `pysmard` logger. The CLI
shows warnings (such as the note on price licensing) on stderr; raise the
detail or keep a full log:

```bash
uv run smard --log-level INFO data 4068
uv run smard --log-file run.log data 4068 --start 2026-01-01
```

## Layout

<!-- docs-layout-start -->

The package follows the [layout shared by every wrapkit-based
wrapper](https://github.com/hmorao95/wrapkit#wrapper-layout): `client.py` is
the only module that makes HTTP requests and `cli.py` holds the command line
and its entry point `pysmard.cli:cli`.

```text
src/pysmard/
  __init__.py          Public package interface for `pysmard`.
  __main__.py          Run the command-line interface as `python -m pysmard`.
  cli.py               Command-line interface of `smard`.
  client.py            Client for SMARD, the electricity market data of the
                       Bundesnetzagentur.
  exceptions.py        Exceptions raised by `pysmard`.
  filters.py           The SMARD filter ids: what each series is, in English
                       and German, and its unit.
  frames.py            SMARD's answers turned into frames: the typed long
                       frame, its rows from chart and table chunks, the tidy
                       shape. No HTTP.
  incremental.py       Which series a stored extract holds and the dates they
                       cover, from which `pysmard.SMARD.update_csv` resumes.
  models.py            The typed record of one SMARD series (`Filter`).
  periods.py           Date bounds in Europe/Berlin time, millisecond
                       timestamps and the chunks that cover a date range. No
                       HTTP.
  selection.py         The regions and resolutions SMARD serves, and the checks
                       of those arguments.
tests/
  conftest.py          Shared pytest fixtures.
  fakes.py             Fakes of SMARD's answers and of requests, shared by the
                       tests.
  test_cli.py          Tests for `pysmard.cli`; the network is faked.
  test_client.py       Tests for `pysmard.client`, on recorded and synthetic
                       answers; the network is faked.
  test_exceptions.py   Tests for `pysmard.exceptions`.
  test_filters.py      Tests for `pysmard.filters`.
  test_frames.py       Tests for `pysmard.frames`.
  test_incremental.py  Tests for `pysmard.incremental` and the CSV updates of
                       `pysmard.SMARD`; the network is faked.
  test_init.py         Tests for the package interface: exports and versions.
  test_live.py         Live smoke test against smard.de (opt in with
                       `-m live`).
  test_main.py         Tests for `python -m pysmard`.
  test_models.py       Tests for `pysmard.models`.
  test_periods.py      Tests for `pysmard.periods`.
  test_selection.py    Tests for `pysmard.selection`.
  fixtures/            Recorded or synthetic answers; NOTICE.md gives their
                       source.
docs/                  Sphinx site.
```

<!-- docs-layout-end -->

## Documentation

A Sphinx documentation site lives under `docs/`: installation, a usage guide,
the layout, the API reference generated from the docstrings and the
changelog. CI builds it on every push and pull request
([Docs workflow](https://github.com/hmorao95/pysmard-client/actions/workflows/docs.yml),
warnings are errors) and publishes it to
<https://hmorao95.github.io/pysmard-client/> from `main`. To build it locally:

```bash
uv sync --group docs
uv run sphinx-build -W --keep-going -b html docs docs/_build/html
```

then open `docs/_build/html/index.html`.

## Development

```bash
uv sync
uv run pytest               # tests on recorded and synthetic answers + coverage
uv run pytest -m live       # one smoke test against SMARD (two requests)
```

Full quality gate (mirrors CI):

```bash
uv run ruff check . && uv run ruff format --check .
uv run codespell src tests docs README.md CHANGELOG.md
uv run deptry src
uv run interrogate -c pyproject.toml src tests   # docstring coverage >= 95%
uv run mypy
uv run ty check
uv run pytest
uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html
```

In a clone, `uv sync` uses Python 3.12, set in `.python-version` (uv downloads
it if needed). Python 3.12 is the minimum supported version; CI runs the
checks on 3.12 and the tests on 3.12 and 3.13.

## Citation

If you use this wrapper, please cite it (see `CITATION.cff`):

> Morão, H. (2026). *pysmard-client* (v0.1.0) [Software].
> https://github.com/hmorao95/pysmard-client

Please also cite the data: "Bundesnetzagentur | SMARD.de", with the series
and the date you retrieved them; see "Data and terms".

## Data and terms

The MIT License covers this code only, not the data.

Data: Bundesnetzagentur, [SMARD.de](https://www.smard.de). SMARD's
[data use page](https://www.smard.de/home/datennutzung) (read 5 December
2026) states:

- The data are published under the
  [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/)
  licence (CC BY 4.0). Under § 111d EnWG they are deemed provided for free
  public use and reuse.
- Required attribution: **"Bundesnetzagentur | SMARD.de"**.
- SMARD accepts no liability for the correctness or completeness of the
  data. SMARD receives the data from ENTSO-E (the ENTSO-E Transparency
  Platform).

**Wholesale prices: licensing status open.** The same page says the
licensing of wholesale prices ("Großhandelspreise") is under legal review in
the procedure HEDWIG and that a new concept is being drawn up. The market
price series (the filters in the `price` category: 4169, 5078, 4996, 4997,
4170 and 252 to 262) are therefore **not** covered by the CC BY statement
above with certainty. Check the
[datennutzung page](https://www.smard.de/home/datennutzung) before
redistributing prices. The client logs a warning once per client when it
fetches a price series.

A credit line could read: *Source: Bundesnetzagentur | SMARD.de, grid load
(filter 410), Germany, hourly, retrieved 5 December 2026; licensed under
CC BY 4.0.*

The test fixtures include trimmed real answers of volume series (CC BY 4.0)
and synthetic answers; no price data (see `tests/fixtures/NOTICE.md`).

This is an independent project, not affiliated with or endorsed by the
Bundesnetzagentur.
