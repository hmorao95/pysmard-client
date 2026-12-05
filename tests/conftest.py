"""Shared pytest fixtures."""

from __future__ import annotations

import pytest
import wrapkit.http


@pytest.fixture(autouse=True)
def sleeps(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> list[float]:
    """
    Record sleeps instead of sleeping, and reset the shared throttle.

    The client's throttle is shared by key across the process. Without this
    every test would wait a second per request and inherit the previous
    test's request history. The live test is left alone: it really waits.

    Args:
        monkeypatch (pytest.MonkeyPatch): Patches the sleeps and the shared
            throttle state.
        request (pytest.FixtureRequest): Tells the live test apart.

    Returns:
        list[float]: Every sleep requested during the test, in order.
    """
    recorded: list[float] = []
    if request.node.get_closest_marker("live"):
        return recorded
    monkeypatch.setattr(wrapkit.http, "_SHARED", {})
    monkeypatch.setattr("wrapkit.http.time.sleep", recorded.append)
    return recorded
