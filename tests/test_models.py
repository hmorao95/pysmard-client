"""Tests for :mod:`pysmard.models`."""

from __future__ import annotations

from pysmard import models


def test_filter_record() -> None:
    """A Filter holds its id, names, category and unit, and knows prices."""
    price = models.Filter(4169, "Price DE/LU", "Marktpreis: DE/LU", "price", "EUR/MWh")
    load = models.Filter(410, "Grid load", "Netzlast", "consumption", "MWh")
    assert price.is_price
    assert not load.is_price
    assert hash(load) == hash(
        models.Filter(410, "Grid load", "Netzlast", "consumption", "MWh")
    )
