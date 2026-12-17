# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com),
and this project adheres to [Semantic Versioning](https://semver.org).

## [Unreleased]

### Changed

- Code moved to the standard wrapper layout: `core.py` is split into
  `client.py` (`SMARD`, the only module that makes HTTP requests), `cli.py`
  (the Fire CLI), `exceptions.py` (`SMARDError`), `models.py` (`Filter`,
  moved from `filters.py`), `selection.py`, `periods.py`, `frames.py` and
  `incremental.py`; the filter lookups (`find_filters`, `filter_id`,
  `filters`) joined the table in `filters.py`. The console script now
  targets `pysmard.cli:cli`, and the package defines `__version__`. Public
  imports from `pysmard` are unchanged (`pysmard.main` is the same function
  as `pysmard.cli.cli`).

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

### Changed

- Require wrapkit 0.7 (`wrapkit>=0.7,<0.8`).
- Require wrapkit 0.6 (`wrapkit>=0.6,<0.7`), whose `write_frame`
  refuses Excel output to a `.xls` name instead of writing an `.xlsx`
  workbook under it.
- Development: the pre-commit hooks are pinned to commit SHAs and now also
  validate `pyproject.toml`, check that `uv.lock` is current and lint the
  workflows (zizmor, actionlint, check-github-workflows). The repository
  gained a pull request template and an `.editorconfig`.
- Renamed to `pysmard-client` (was `smard-api`): the PyPI distribution and the repository (and the console command, where it carried the old name). The import package is unchanged.
- Published to PyPI as `pysmard-client`; wrapkit now comes from PyPI
  (`wrapkit>=0.4,<0.5`).
- Python 3.12 is the minimum supported version (3.10 reached end of life in
  October 2026).
- Lock refreshed; soupsieve 4.x (security fixes).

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

[Unreleased]: https://github.com/hmorao95/pysmard-client/commits/main
