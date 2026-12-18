"""This module holds a live smoke test against smard.de (opt in with ``-m live``)."""

from __future__ import annotations  # For postponed evaluation of annotations

import pytest  # For the live marker

from pysmard import SMARD  # For the client under test


# --------------------------------------------------------------------------- #
# Live
# --------------------------------------------------------------------------- #
@pytest.mark.live
def test_live_smoke() -> None:
    """This function checks that one small chunk of grid load comes from the real service (two requests)."""
    frame = SMARD().get_data(410, "DE", "hour")
    assert not frame.empty
    assert set(frame["unit"]) == {"MWh"}
    assert frame["value"].between(10_000, 120_000).all()
