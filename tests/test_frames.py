"""Tests for :mod:`pysmard.frames`."""

from __future__ import annotations

from pysmard import frames


def test_empty_frame_has_the_columns() -> None:
    """An empty result keeps the long frame's columns."""
    empty = frames._empty()
    assert empty.empty
    assert list(empty.columns) == frames._COLUMNS
