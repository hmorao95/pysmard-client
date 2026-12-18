"""This module tests :mod:`pysmard.exceptions`."""

from __future__ import annotations  # For postponed evaluation of annotations

from wrapkit import http  # For the wrapkit rate-limit error

import pysmard  # For the package's re-exports
from pysmard import exceptions  # For the exceptions under test


def test_exception_classes() -> None:
    """This function checks that the exception classes, their hierarchy and their re-exports are right."""
    assert exceptions.RateLimitError is http.RateLimitError
    assert issubclass(exceptions.SMARDError, RuntimeError)
    assert pysmard.SMARDError is exceptions.SMARDError
