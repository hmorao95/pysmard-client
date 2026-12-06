# CLAUDE.md

This project's agent instructions live in [AGENTS.md](AGENTS.md). Read and follow
them.

@AGENTS.md

Key reminders for this repo:

- No response cache: never store API answers on disk (see AGENTS.md).
- Run the full quality gate before committing (see AGENTS.md): ruff,
  ruff-format, codespell, deptry, interrogate, mypy, ty, pytest, docs build.
- Branch, open a PR, squash-merge when CI is green.
- Commit as the repository owner.
- Never commit price data (filters in the `price` category) in fixtures:
  their licensing is under review at SMARD. Price tests use synthetic values.
- Tests never call SMARD (`tests/conftest.py` records sleeps and resets the
  shared throttle).
- Releases bump the version in `pyproject.toml`, `CITATION.cff`, the README
  citation and `uv.lock` together. Publishing to PyPI is manual and not set up.
- Citation and data terms: keep `CITATION.cff`, the README citation and the README
  "Data and terms" section up to date; commit or ship nothing that SMARD's terms forbid redistributing (the test fixtures are real SMARD answers, CC BY 4.0).
