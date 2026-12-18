"""This module tests :mod:`pysmard.frames`."""

from __future__ import annotations  # For postponed evaluation of annotations

from pysmard import frames  # For the frame helpers


def test_empty_frame_has_the_columns() -> None:
    """This function checks that an empty result keeps the long frame's columns."""
    empty = frames._empty()
    assert empty.empty
    assert list(empty.columns) == frames._COLUMNS
