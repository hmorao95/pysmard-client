"""This module tests :mod:`pysmard.selection`."""

from __future__ import annotations  # For postponed evaluation of annotations

import pytest  # For raises checks

from pysmard import selection  # For the argument checks under test


# --------------------------------------------------------------------------- #
# Arguments
# --------------------------------------------------------------------------- #
def test_region_and_resolution() -> None:
    """This function checks that codes are checked and spelled as SMARD spells them."""
    assert selection._region("de-lu") == "DE-LU"
    assert selection._region("tennet") == "TenneT"
    with pytest.raises(ValueError, match="Unknown SMARD region"):
        selection._region("FR")
    assert selection._resolution("Quarter-Hour") == "quarterhour"
    assert selection._resolution("15min") == "quarterhour"
    assert selection._resolution("daily") == "day"
    with pytest.raises(ValueError, match="Unknown SMARD resolution"):
        selection._resolution("minute")
