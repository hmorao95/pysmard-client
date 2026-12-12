"""
Exceptions raised by :mod:`pysmard`.

:class:`SMARDError` is raised when SMARD answers with an error (no data for
a combination, a bad answer), and :class:`RateLimitError` (from
:mod:`wrapkit.http`) when a client is asked to go faster than
:data:`pysmard.SMARD_LIMIT`.
"""

from __future__ import annotations

from wrapkit.http import RateLimitError

__all__ = ["RateLimitError", "SMARDError"]


class SMARDError(RuntimeError):
    """An error answer from SMARD (no data for a combination, a bad answer)."""
