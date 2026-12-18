"""This module provides shared pytest fixtures."""

from __future__ import annotations  # For postponed evaluation of annotations

import pytest  # For the autouse fixture

# wrapkit's fixtures: recorded sleeps, fresh throttles.
pytest_plugins = ["wrapkit.testing"]


@pytest.fixture(autouse=True)
def sleeps(wrapkit_fresh_throttles: None, wrapkit_sleeps: list[float]) -> list[float]:
    """
    This function records sleeps instead of sleeping, and resets the shared throttle.

    The client's throttle is shared by key across the process. Without this
    every test would wait a second per request and inherit the previous
    test's request history. wrapkit's clock moves on only by the sleeps
    recorded, so the waits are exact. The live test is left alone: it really
    waits.

    Args:
        wrapkit_fresh_throttles (None): Clears the shared throttle state.
        wrapkit_sleeps (list[float]): The sleeps wrapkit asked for.

    Returns:
        list[float]: Every sleep requested during the test, in order.
    """
    return wrapkit_sleeps
