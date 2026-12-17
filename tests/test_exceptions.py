"""Tests for :mod:`pysmard.exceptions`."""

from __future__ import annotations

from wrapkit import http

import pysmard
from pysmard import exceptions


def test_exception_classes() -> None:
    """The exception classes, their hierarchy and their re-exports."""
    assert exceptions.RateLimitError is http.RateLimitError
    assert issubclass(exceptions.SMARDError, RuntimeError)
    assert pysmard.SMARDError is exceptions.SMARDError
