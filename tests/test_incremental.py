"""This module tests :mod:`pysmard.incremental` and the CSV updates of :class:`pysmard.SMARD`; the network is faked."""

from __future__ import annotations  # For postponed evaluation of annotations

from pathlib import Path  # For the temporary CSV paths

import pandas as pd  # For timestamps and reading back the CSV
import pytest  # For parametrisation and raises checks
from wrapkit.incremental import SchemaChangeError  # For the shape-change error

from fakes import (
    FakeSession,  # For the fake session
    Reply,  # For the route type
    hours,  # For hourly values
    make_client,  # For the fake-backed client
    synthetic,  # For synthetic series routes
)
from pysmard import incremental  # For the last-date helper


def _three(t0: int, *values: float) -> dict[str, Reply]:
    """This function builds the routes for a synthetic wind series with one chunk."""
    return synthetic(4067, "DE", {t0: hours(t0, *values)})


@pytest.mark.parametrize("tidy", [False, True])
def test_update_csv(tmp_path: Path, *, tidy: bool) -> None:
    """This function checks that update_csv creates the CSV, then adds new rows and revisions, then reports it up to date."""
    t0 = 1_700_000_000_000
    path = tmp_path / "wind.csv"
    start = pd.Timestamp(t0, unit="ms", tz="UTC")
    created = make_client(FakeSession(_three(t0, 1, 2))).update_csv(
        path, 4067, start=start, tidy=tidy
    )
    assert len(created) == 2
    client = make_client(FakeSession(_three(t0, 1, 2.5, 3)))
    delta = client.update_csv(path, 4067, tidy=tidy)
    assert delta["value"].tolist() == [2.5, 3]
    stored = pd.read_csv(path)
    assert stored["value"].tolist() == [1, 2.5, 3]
    assert pd.to_datetime(stored["date"], utc=True).is_monotonic_increasing
    assert client.update_csv(path, 4067, tidy=tidy).empty
    fresh = make_client(FakeSession(_three(t0, 1, 2.5, 3, 4)))
    new = fresh.new_observations(path, 4067, start=start, tidy=tidy)
    assert new["value"].tolist() == [4]


def test_update_csv_edges(tmp_path: Path) -> None:
    """This function checks that nothing fetched writes nothing; a foreign CSV is refused."""
    path = tmp_path / "none.csv"
    empty = make_client(FakeSession(synthetic(4067, "DE", {5: []})))
    assert empty.update_csv(path, 4067).empty
    assert not path.exists()
    foreign = tmp_path / "foreign.csv"
    foreign.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SMARD extract"):
        empty.update_csv(foreign, 4067)
    blank = tmp_path / "blank.csv"
    blank.write_text("filter,date\n,\n", encoding="utf-8")
    assert incremental._last_date(blank) is None


def test_update_csv_refuses_another_shape(tmp_path: Path) -> None:
    """This function checks that switching to the tidy shape raises, and an empty fetch leaves the file."""
    t0 = 1_700_000_000_000
    path = tmp_path / "wind.csv"
    start = pd.Timestamp(t0, unit="ms", tz="UTC")
    client = make_client(FakeSession(_three(t0, 1, 2)))
    client.update_csv(path, 4067, start=start)
    written = path.read_bytes()
    with pytest.raises(SchemaChangeError):
        client.update_csv(path, 4067, start=start, tidy=True)
    assert path.read_bytes() == written
    # Nothing fetched leaves a stored file as it is.
    empty = make_client(FakeSession(synthetic(4067, "DE", {5: []})))
    assert empty.update_csv(path, 4067).empty
    assert path.read_bytes() == written


def test_new_observations_against_frame() -> None:
    """This function checks that, against a frame, unchanged rows are left out."""
    t0 = 1_700_000_000_000
    client = make_client(FakeSession(_three(t0, 1, 2)))
    prior = client.get_data(4067)
    assert client.new_observations(prior, 4067).empty
    assert len(client.new_observations(prior.iloc[:1], 4067)) == 1
