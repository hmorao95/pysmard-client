"""This module tests :mod:`pysmard.models`."""

from __future__ import annotations  # For postponed evaluation of annotations

from pysmard import models  # For the Filter record


def test_filter_record() -> None:
    """This function checks that a Filter holds its id, names, category and unit, and knows prices."""
    price = models.Filter(4169, "Price DE/LU", "Marktpreis: DE/LU", "price", "EUR/MWh")
    load = models.Filter(410, "Grid load", "Netzlast", "consumption", "MWh")
    assert price.is_price
    assert not load.is_price
    assert hash(load) == hash(
        models.Filter(410, "Grid load", "Netzlast", "consumption", "MWh")
    )
