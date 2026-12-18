"""
This module defines the exceptions raised by :mod:`pysmard`.

:class:`SMARDError` is raised when SMARD answers with an error (no data for
a combination, a bad answer), and :class:`RateLimitError` (from
:mod:`wrapkit.http`) when a client is asked to go faster than
:data:`pysmard.SMARD_LIMIT`.
"""

from __future__ import annotations  # For postponed evaluation of annotations

from wrapkit.http import RateLimitError  # For re-exporting the rate-limit error

__all__ = ["RateLimitError", "SMARDError"]


class SMARDError(RuntimeError):
    """This class is an error answer from SMARD (no data for a combination, a bad answer)."""
