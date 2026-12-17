"""Tests for :mod:`pysmard.cli`; the network is faked."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import fire
import pytest

from fakes import TABLE_WEEK, FakeResponse, FakeSession, make_client, table_routes
from pysmard import cli


# --------------------------------------------------------------------------- #
# Command line
# --------------------------------------------------------------------------- #
@pytest.fixture
def cli_session(monkeypatch: pytest.MonkeyPatch) -> FakeSession:
    """Make every CLI client use one fake session."""
    # The recorded index lists a week between the two recorded chunks.
    gap = "chart_data/4068/DE/4068_DE_hour_1795388400000.json"
    session = FakeSession({**table_routes(), gap: FakeResponse(200, {"series": []})})
    monkeypatch.setattr(cli, "SMARD", lambda: make_client(session))
    return session


def _cli(*args: str) -> Any:
    """Run a CLI command through fire."""
    return fire.Fire(cli._Cli, command=list(args))


def test_cli_commands(
    cli_session: FakeSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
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
    cli_session: FakeSession,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An expected error prints one line and exits with code 1."""
    monkeypatch.setattr(sys, "argv", ["smard", "data", "nonsense filter"])
    with pytest.raises(SystemExit) as info:
        cli.cli()
    assert info.value.code == 1
    assert "Error: No SMARD filter" in capsys.readouterr().err
    monkeypatch.setattr(
        sys, "argv", ["smard", "data", "4068", "--region", "AT", "--resolution", "week"]
    )
    with pytest.raises(SystemExit):
        cli.cli()
    assert "HTTP 404" in capsys.readouterr().err
