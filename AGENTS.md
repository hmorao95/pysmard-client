# Agent guide

Instructions for AI coding agents working in this repository. Human contributors
may find it useful too.

## What this is

`pysmard-client` (import package `pysmard`) is a small, typed Python wrapper around
the chart data of SMARD (https://www.smard.de), the electricity market data
platform of the Bundesnetzagentur. It fetches any date range of a series by
reading the series' chunk index and only the chunks that cover the range;
returns pandas or polars DataFrames with UTC and Europe/Berlin dates; ships
a table of SMARD's filter ids with English and German names; gives the
latest value, the chunk list and quarter-hour table files; keeps CSV
extracts current incrementally; and has a python-fire CLI (`smard`). No key.

Layout:

- `src/pysmard/`: the package.
  - `__init__.py`: re-exports the public API and holds `__version__`.
    `pysmard.filters` there is the `filters()` function, not the module.
  - `__main__.py`: only enables `python -m pysmard` (runs `cli.cli`).
  - `cli.py`: the Fire CLI (`_Cli`) and the console-script entry point
    `cli()`; `main` is the same function, kept for `from pysmard import main`.
  - `client.py`: `SMARD`, the only module that makes HTTP requests (`_get`,
    `BASE_URL`, `SMARD_LIMIT`), and the package logger. `SMARD` is built on
    wrapkit's `BaseClient`, which owns the session (`close`, `with`), the
    User-Agent, the timeout, the retries and the throttle.
  - `exceptions.py`: `SMARDError` and wrapkit's `RateLimitError`.
  - `models.py`: `Filter`.
  - `filters.py`: the filter table (`FILTERS`) and its lookups
    (`find_filters`, `filter_id`, `filters`, `_filter_ids`).
  - `selection.py`: `REGIONS`, `RESOLUTIONS` and their checks.
  - `periods.py`: `TIMEZONE`, the date bounds and the chunk selection.
  - `frames.py`: the typed long frame, the rows of chart and table chunks and
    the tidy shape.
  - `incremental.py`: the dates each series of a stored CSV covers (`_spans`)
    and the check for files that hold the forecast load as the load
    (`_refuse_forecast`).
- `tests/`: pytest suite on recorded and synthetic SMARD answers
  (`tests/fixtures/`, volume series only, CC BY 4.0; see its `NOTICE.md`),
  one `test_<module>.py` per module, plus `test_live.py`. No network.
- `outputs/`: default destination for CLI extracts (contents gitignored).
- `docs/`: Sphinx site (MyST pages, autodoc API reference), built by
  `.github/workflows/docs.yml` and deployed to GitHub Pages
  (https://hmorao95.github.io/pysmard-client/) from `main`.

Shared plumbing comes from [`wrapkit`](https://github.com/hmorao95/wrapkit),
from PyPI (`wrapkit>=0.11,<0.12` in `pyproject.toml`): the client base class
(`wrapkit.client.BaseClient`, with `RateLimit`, the throttle and the
retries), the package logger, CLI logging and `run()`, the tidy and polars
helpers, the incremental-update helpers and `write_frame`. Fix shared bugs
there, release a version, then bump the requirement here.

## SMARD limits and quirks (keep handling them)

- No official API document. The community OpenAPI description is
  https://github.com/bundesAPI/smard-api (`openapi.yaml`). Paths:
  `chart_data/{filter}/{region}/index_{resolution}.json` (chunk starts, ms
  UTC), `chart_data/{filter}/{region}/{filter}_{region}_{resolution}_{ts}.json`
  (`series` of `[ms, value|null]`), and
  `table_data/{filter}/{region}/{filter}_{region}_quarterhour_{ts}.json`
  (older weeks only; 404 for recent weeks of many series).
- Hourly and quarter-hour chunks hold a week from Monday 00:00 Berlin; day,
  week, month and year chunks hold a year. `_chunks_for` picks chunks by
  their start and the next one's start, so it does not depend on that.
- No published limit, no API terms, and `robots.txt` answers 404 (checked
  2026-12-05): `SMARD_LIMIT` is a conservative one request a second, key
  `www.smard.de`, no daily quota. Keep the README's "Request limits" in step.
- A 404 means SMARD has no file for that filter, region and resolution; it is
  raised as `SMARDError` and not retried. 429 and 5xx are retried by
  `get_with_retries`.
- The latest chunk is padded with `null` up to its end (31 December for daily
  data): those rows are dropped unless `keep_missing=True`. An update resumes
  from the last stored *value*, not from the last stored date.
- The filter table (`filters.py`) was checked against the spec and the live
  service on 2026-12-05: `125` is the PV forecast (the spec's enum says
  `126`, which answers large negative numbers and is left out); `258` is
  Sweden 4 (the spec says Polen twice); `411` (grid-load forecast) is not in
  the spec. Re-check before changing an entry.
- SMARD labels a forecast like the measured series, under another heading
  ("Prognostizierter Stromverbrauch: Netzlast"). A label without its heading
  must not give the forecast when a measured series has the word too:
  `filter_id` refuses a text that several names contain, also after a heading
  that does not say forecast (`Erzeugung: Onshore`), and `Netzlast` is the
  measured load (410). A forecast without a measured namesake
  (`Wind und Photovoltaik`, 5097) logs a warning.
- Dates: `date` is UTC (unique across DST), `date_local` Europe/Berlin. A
  naive `start`/`end` is Berlin time; a date-only `end` covers that whole
  day, month or year. Text must be ISO 8601 or `YYYYMMDD` (`_bound`): pandas
  would read `01.11.2026` as 11 January.

## Data and licensing

- Volume series are CC BY 4.0, credit "Bundesnetzagentur | SMARD.de"
  (https://www.smard.de/home/datennutzung, read 2026-12-05).
- The licensing of wholesale prices is under legal review (procedure HEDWIG).
  **Never commit price data** (the `price` category) in fixtures or docs;
  price tests use synthetic values, labelled as such. The client logs a
  warning once per client when a price series is fetched.

## Setup

```bash
uv sync
```

`.python-version` pins Python 3.12, the minimum supported version. CI runs the
checks on 3.12 via `UV_PYTHON`, and the tests on 3.12 and 3.13.

## Quality gate (must pass before every commit)

```bash
uv run ruff check .
uv run ruff format --check .
uv run codespell src tests docs README.md CHANGELOG.md
uv run deptry src
uv run interrogate -c pyproject.toml src tests         # docstring coverage >= 95%
uv run mypy                                             # strict
uv run ty check
uv run pytest                                           # coverage >= 95%; also pyproject == CITATION == README
uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html
```

`uv run pytest -m live` runs one smoke test against SMARD (two requests).

Do not weaken the gate to make it pass. Fix the code, or add a narrowly
scoped ignore with a comment explaining why.

`uvx pre-commit run --all-files` runs the hooks in `.pre-commit-config.yaml`
(install them once with `uvx pre-commit install`). Besides ruff, codespell,
mypy and ty they check `pyproject.toml` (validate-pyproject), that `uv.lock`
matches it (uv-lock), and the workflows (zizmor, actionlint,
check-github-workflows). mypy and ty run through `uv run`, at the locked
versions; every other hook is pinned to a commit SHA. Update them with
`uvx pre-commit autoupdate --freeze`, then set ruff and codespell back to the
versions in `uv.lock` if it moved them past those.

## Conventions

- **Docstrings**: Google style with typed `Args:` / `Returns:` / `Raises:`.
- **Typing**: `mypy --strict`; `from __future__ import annotations`.
- **Exceptions**: assign the message to `msg`, then raise. API errors are
  `SMARDError` (a `RuntimeError`); bad arguments are `ValueError`.
- **HTTP**: every request goes through `SMARD._get`, which hands it to
  `BaseClient._send` (retries, and the throttle shared under
  `www.smard.de`) and reports a 404 as "no data" with the path. The
  `BaseClient` hooks keep the rest: `_check` raises `SMARDError` for any
  other error status, `_decode_json` for an answer that is not JSON, and
  `_announce` logs no request line (wrapkit's DEBUG answer line names each
  request). `force_user_agent` stays off: a session the client creates
  carries the client's User-Agent, a caller's session keeps its own. Tests
  stub the session.
- **Naming**: SMARD calls its series ids "filters"; parameters keep the name
  `filter` (ruff's builtins check ignores it, see `pyproject.toml`).
- **No cache**: the client stores no answers on disk. Do not add a cache;
  files are written only by the exports the user asks for. The only memo is
  the per-client chunk index (`_index`), in memory.

## Tests

- Never hit the network: use `FakeSession` / `make_client` in
  `tests/fakes.py`. The fake session answers from routes, then from the
  fixture named after the requested file, else 404. `synthetic` builds
  routes for a made-up series.
- `tests/conftest.py` loads `wrapkit.testing` (`pytest_plugins`); its autouse
  `sleeps` fixture turns on `wrapkit_sleeps` (sleeps recorded, not slept,
  on a clock that moves only by them) and `wrapkit_fresh_throttles`. Never
  patch `wrapkit.http` internals.
- CLI tests drive fire directly: `fire.Fire(cli._Cli, command=[...])`.

## Writing for human readers

- Code comments, docstrings, docs, changelog entries, commit messages and PR
  descriptions are read later by someone who was not in the session that
  wrote them. Write for that person.
- Describe the final code and what you verified, not what you tried. Start
  with the behaviour a user sees, or the problem being fixed, then the
  implementation. Name functions, files and parameters as they are spelled
  in the code.
- Leave out rejected approaches, intermediate edits, the tools and local
  commands you used, branch or draft status and the history of the session,
  unless the reader needs them to understand the change.
- A PR description says what changed and why. It does not list the checks CI
  runs; it does mention what a reviewer cannot see from CI, such as a run
  against SMARD or a decision about its data terms (prices especially).
- Keep existing comments that are still useful; change them only when the
  change makes them wrong.
- Before you finish, reread each text you changed as a reader who has none of
  the session's context.

## Code review

- Review thoroughly: report bugs, regressions, missing or weak tests, unclear
  code, needless complexity and anything that departs from this guide.
- Number the findings and order them from most to least severe. Give the file
  and line for each, and say whether it blocks the merge.
- Review the change itself: leave pre-existing problems in code it does not
  touch out of the review, and do not hold human authors to rules meant only
  for agents (committing as the repo owner, for example).

## Citation and data terms

Keep `CITATION.cff` and the README citation in step with each release (the
author e-mail is the GitHub no-reply address), and keep the README "Data and
terms" section true: the MIT License covers the code only, SMARD's CC BY 4.0
terms and credit line are stated, and nothing that SMARD's terms forbid
redistributing is committed or shipped in the package.

## Git and releases

- Work on a branch, open a PR, squash-merge once CI is green.
- Commit as the repo owner. Do not skip hooks.
- Releasing (SemVer): move `[Unreleased]` items under a dated section, bump
  the version in `pyproject.toml`, `__version__` in `src/pysmard/__init__.py`,
  `CITATION.cff`, the README citation and `uv.lock`, then `git tag -a vX.Y.Z` and `gh release create vX.Y.Z`.
- A published GitHub release publishes to PyPI as `pysmard-client`:
  `.github/workflows/publish.yml` (uv build + `uv publish` via PyPI Trusted
  Publishing, no token) runs on `release: published`, from the release tag, and
  first checks that the tag, `pyproject`, `CITATION` and `__version__` versions
  agree. It needs the `pypi` environment and the PyPI trusted publisher.
- Workflow actions are pinned to commit SHAs (the version in a comment);
  Dependabot keeps the pins current, offering only releases at least seven
  days old.
