"""Live smoke test against smard.de (opt in with ``-m live``)."""

from __future__ import annotations

import pytest

from pysmard import SMARD


# --------------------------------------------------------------------------- #
# Live
# --------------------------------------------------------------------------- #
@pytest.mark.live
def test_live_smoke() -> None:
    """One small chunk of grid load from the real service (two requests)."""
    frame = SMARD().get_data(410, "DE", "hour")
    assert not frame.empty
    assert set(frame["unit"]) == {"MWh"}
    assert frame["value"].between(10_000, 120_000).all()
