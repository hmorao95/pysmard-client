# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com),
and this project adheres to [Semantic Versioning](https://semver.org).

## [Unreleased]

## [0.2.0] - 2026-12-26

### Fixed

- **The same name now returns another series: `Netzlast` gives the measured grid
  load (filter 410), no longer its forecast (411)**, in every method and on the
  command line. 0.1.0 gave the forecast. The two are close (in the week of 21
  December 2026 the forecast was 3.2% higher on average and at most 13% off in
  an hour), so the values do not show it; the columns `filter` (411) and
  `filter_name` ("Forecast grid load") do. **Every extract fetched by the name
  `Netzlast` must be fetched again**, unless the forecast was meant. The id 410
  and the names `Total (grid load)` and `Gesamt (Netzlast)` were right. The
  forecast is still there as 411, `Forecast grid load` or
  `Prognostizierter Stromverbrauch: Netzlast`.

  `update_csv` and `new_observations` do not add measured load to such an
  extract: when it holds 411 and not 410, asking for 410 alone raises
  `ValueError`, before the file is touched. Delete the file and fetch the whole
  range again. To keep both series in one file, ask for `"410,411"`. Rows that
  your own code appends to a file are not checked: look at the `filter` column.

  A call that names both, such as `"410,Netzlast"`, gave the load and its
  forecast; it now raises `ValueError`, since both mean 410. Write `"410,411"`.
  In a file that already holds both, `Netzlast` alone now updates 410 and leaves
  the forecast as it is.
- **The names `Gesamt`, `Onshore`, `Offshore` and `Sonstige` now raise
  `ValueError`** with the ids to choose from, as `Photovoltaik` did. They gave
  forecasts, although measured series have the same word in their names. Replace
  them by an id:
  - `Gesamt`: 122 for the forecast of total generation, as before; 410 for the
    measured grid load, "Gesamt (Netzlast)";
  - `Onshore`: 123 for the forecast, as before; 4067 for measured onshore wind;
  - `Offshore`: 3791 for the forecast, as before; 1225 for measured offshore
    wind;
  - `Sonstige`: 715 for the forecast, as before; 1227 (other conventional) or
    1228 (other renewables) for measured generation.

  The same holds for these words after a heading that does not say forecast, such
  as `Stromverbrauch: Netzlast` or `Erzeugung: Onshore`. Extracts fetched by any
  of these names hold forecasts: fetch them again if you meant the measured
  series.
- `Wind und Photovoltaik` and `wind and photovoltaics` still give a forecast
  (5097), since the table has no measured series of that name. They now log a
  warning that says so, which the command line shows; the id and the full names
  do not.
- A filter, region or resolution added to an existing file with `update_csv` got
  only the last seven days, without a message, and later runs never filled the
  gap. It is now fetched from the first date in the file. 0.1.0 has the fault,
  and a later run cannot tell such a gap from a series that begins late. **If you
  added a series to a file**, run `update_csv` once in Python for that series
  with the file's first date as `start` (`update_csv(path, 4067,
  start="2026-01-01")`), or delete the file and run the command again.
  `update-csv` ignores `--start` once the file exists.
- `update_csv(..., keep_missing=True)` on daily data stopped filling the file
  until 24 December. SMARD pads the daily file of the running year with empty
  values to 31 December; these rows are stored, and the next update began seven
  days before the last of them. It now begins before the last stored value.
  Hourly and quarter-hour files lost no hour, but most values of the week before
  were not compared again, so revisions of them can be missing. 0.1.0 has the
  fault; weekly and monthly files are not affected, nor is a file kept
  without `keep_missing`. **To repair a file**, run `update_csv` once with the
  first day that has no value as `start`; for the revisions of hourly data, with
  the first day in doubt.
- `update_csv` counted the look-back of a file that holds only forecasts from
  their last date, which lies ahead of today, so it compared fewer past days than
  `lookback_days` says. It now counts from today.
- The second run of `update_csv` on a file shorter than the look-back added rows
  from before the first run's range and reported them as new: up to seven days
  for a file begun without `start`, and for `update-csv --start` given twice with
  a recent date. An update now goes no further back than the first date in the
  file. The rows added are right; cut them by date if you do not want them.
- A `start` or `end` in another spelling than `2026-11-30` was misread without
  a message, since 0.1.0. An end written `20261130`, `2026/11/30` or
  `30.11.2026` lost the last 23 hours of that day, `2026/11` and `2026-Q2` kept
  a single hour, and `01.11.2026` or `01/11/2026` was read as 11 January. Now
  `20261130`, `2026/11/30` and `2026/11` cover the whole day or month, and
  every spelling that is not year, month, day raises `ValueError` with the ones
  to use. **Fetch again** the extracts made with such dates.

  A year given as a number (`end=2025`) returned no rows, and `start=2025` every
  row since the series began; both now mean the year, as the text does.

  **Behaviour change:** words such as `1 June 2026` or `today`, which worked as a
  start, are refused too.

### Changed

- `update_csv` runs on wrapkit's shared update, `update_frame`, instead of
  chaining `read_existing`, `select_new`, `upsert` and `write_frame` itself.
  What it adds, keeps and returns is unchanged (the seven-day look-back, the
  row key, a changed value as the only revision, nothing written when nothing
  was fetched), but:
  - the first run's file is sorted by the key like every later one (it used
    to keep the fetch order);
  - a stored file with other columns (the tidy shape against the default
    one) raises `wrapkit.incremental.SchemaChangeError` instead of being
    merged into a mixed file.

## [0.1.0] - 2026-12-19

The first release on PyPI (`pip install pysmard-client`).

### Changed

- This is the first release on PyPI, as `pysmard-client`. A published GitHub
  release now publishes to PyPI (`publish.yml`, with no manual trigger); the
  docs deploy to GitHub Pages (<https://hmorao95.github.io/pysmard-client/>)
  from `main` instead of only being built; CI runs the tests on Python 3.12
  and 3.13. The README installs from PyPI.
- Require wrapkit 0.11 (`wrapkit>=0.11,<0.12`). Every answer the client receives is now recorded with its time and hashes, the client can record and replay snapshots, and files written through `wrapkit.io.write_frame` are now the same bytes on every run and OS (CSV with `\n` line endings).
  The test double `FakeResponse` now carries a `content` body: wrapkit records an answer only when it has one, and logs a DEBUG line when it has none, which broke `test_only_the_answer_is_logged`.
- Every import carries a comment on what the module uses it for, and every
  docstring summary starts with "This module", "This class", "This method" or
  "This function".
- Require wrapkit 0.9 (`wrapkit>=0.9,<0.10`).
- Require wrapkit 0.8 (`wrapkit>=0.8,<0.9`).
- `SMARD` is built on wrapkit's `BaseClient` (`wrapkit.client`), which now
  provides the session handling, the User-Agent, the timeout, the retries
  and the throttle; this needs wrapkit 0.7 (`wrapkit>=0.7,<0.8`). The
  constructor, methods, return values, errors and their messages, the log
  lines, `repr` and the CLI are unchanged; nothing is cached, as before.
  Small differences:
  - the client can be used in a `with` block or closed with `close()`,
    which closes a session it created (a caller's is left open), and it has
    `user_agent` and `retries` attributes; `session` is now a read-only
    property;
  - the User-Agent carries the installed version (`pysmard-client/<version>`)
    instead of `0.1`;
  - a caller's session that still has requests' own User-Agent
    (`python-requests/...`) now sends the client's; a session with a
    User-Agent of its own keeps it, as before;
  - a transport error (`requests.ConnectionError`, ...) is re-raised as the
    same type without the original exception chained to it.
- Code moved to the standard wrapper layout: `core.py` is split into
  `client.py` (`SMARD`, the only module that makes HTTP requests), `cli.py`
  (the Fire CLI), `exceptions.py` (`SMARDError`), `models.py` (`Filter`,
  moved from `filters.py`), `selection.py`, `periods.py`, `frames.py` and
  `incremental.py`; the filter lookups (`find_filters`, `filter_id`,
  `filters`) joined the table in `filters.py`. The console script now
  targets `pysmard.cli:cli`, and the package defines `__version__`. Public
  imports from `pysmard` are unchanged (`pysmard.main` is the same function
  as `pysmard.cli.cli`).
- Require wrapkit 0.6 (`wrapkit>=0.6,<0.7`), whose `write_frame`
  refuses Excel output to a `.xls` name instead of writing an `.xlsx`
  workbook under it.
- Development: the pre-commit hooks are pinned to commit SHAs and now also
  validate `pyproject.toml`, check that `uv.lock` is current and lint the
  workflows (zizmor, actionlint, check-github-workflows). The repository
  gained a pull request template and an `.editorconfig`.
- Renamed to `pysmard-client` (was `smard-api`): the PyPI distribution and the repository (and the console command, where it carried the old name). The import package is unchanged.
- wrapkit now comes from PyPI (`wrapkit>=0.4,<0.5`).
- Python 3.12 is the minimum supported version (3.10 reached end of life in
  October 2026).
- Lock refreshed; soupsieve 4.x (security fixes).

### Added

- `SMARD` client for the chart data behind https://www.smard.de.
- `SMARD.get_data`: one or more filters (ids or English/German names) for a
  region and resolution over any date range; reads each series' chunk index
  once per client and fetches only the chunks that cover the range; returns
  `date` (UTC), `date_local` (Europe/Berlin), `filter`, `filter_name`,
  `region`, `resolution`, `value` and `unit` (MWh or EUR/MWh); drops SMARD's
  trailing nulls unless `keep_missing=True`; the tidy shape shared with the
  sibling wrappers; polars output.
- `SMARD.latest`, `SMARD.index`, `SMARD.table_data` (quarter-hour table
  files), `SMARD.clear`.
- The filter table `FILTERS` (38 series, English and German names, category,
  unit), checked against the community OpenAPI description and the live
  service: `125` (not `126`) is the photovoltaics forecast, `258` is Sweden 4
  (not Poland), `411` is the grid-load forecast. `filters`, `find_filters`
  and `filter_id` look them up.
- `to_csv`, `to_excel`, `to_parquet`, `to_json`, `new_observations` and
  `update_csv` (incremental, with a seven-day look-back for revisions).
- Request limit `SMARD_LIMIT`: one request a second. SMARD publishes no limit,
  API terms or robots.txt (checked 2026-12-05), so this is a conservative
  choice.
- A once-per-client warning that SMARD's wholesale price data have an open
  licensing status.
- The `smard` command-line interface: `data`, `latest`, `filters`, `index`,
  `table`, `update-csv`.

### Security

- Requires wrapkit 0.5 (was 0.4.0 or later), which carries wrapkit 0.4.1's
  security fixes. Excel output stored text starting with `=` from the source
  as a live formula, which ran when the file was opened; it is now stored as
  text. A secret logged by a child logger reached the console and
  `--log-file` unmasked. An unexpected CLI error printed its traceback, with
  any secret in a URL, in clear; it is now masked and exits 1.
- The workflows pin every action to a commit SHA, check out without keeping
  the token (`persist-credentials: false`), and give write permissions only
  to the job that needs them. Dependabot waits seven days before proposing a
  new release.

[Unreleased]: https://github.com/hmorao95/pysmard-client/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/hmorao95/pysmard-client/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/hmorao95/pysmard-client/releases/tag/v0.1.0
