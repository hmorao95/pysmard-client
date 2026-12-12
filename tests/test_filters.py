"""Tests for :mod:`pysmard.filters`."""

from __future__ import annotations

import importlib

import pytest

from pysmard import SMARD
from pysmard.filters import FILTERS, filter_id, filters, find_filters

# ``pysmard.filters`` is the filters() function, so take the module by name.
filters_module = importlib.import_module("pysmard.filters")


# --------------------------------------------------------------------------- #
# Filters
# --------------------------------------------------------------------------- #
def test_filter_table_checked_against_spec() -> None:
    """The spec's disagreements are resolved as documented."""
    assert FILTERS[125].name == "Forecast generation: photovoltaics"
    assert 126 not in FILTERS
    assert FILTERS[257].name_de == "Marktpreis: Polen"
    assert FILTERS[258].name_de == "Marktpreis: Schweden 4"
    assert FILTERS[411].category == "consumption_forecast"
    assert {f.unit for f in FILTERS.values() if f.is_price} == {"EUR/MWh"}
    assert {f.unit for f in FILTERS.values() if not f.is_price} == {"MWh"}
    assert len(FILTERS) == 38


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (4068, 4068),
        ("4068", 4068),
        (" 410 ", 410),
        ("Photovoltaics", 4068),
        ("stromerzeugung: photovoltaik", 4068),
        ("wind onshore", 4067),
        ("Österreich", 4170),
        ("osterreich", 4170),
        ("Grosshandel", None),
        ("Schweden", 258),
        ("Residuallast", 4359),
        (999, 999),
    ],
)
def test_filter_id(name: object, expected: int | None) -> None:
    """Ids pass through; names match exactly, or as the only match."""
    if expected is None:
        with pytest.raises(ValueError, match="No SMARD filter"):
            filter_id(name)
    else:
        assert filter_id(name) == expected
        assert SMARD.filter_id(name) == expected


def test_filter_id_ambiguous_and_bool() -> None:
    """A name shared by several filters, and booleans, are refused."""
    with pytest.raises(ValueError, match="several SMARD filters"):
        filter_id("Photovoltaik")
    with pytest.raises(ValueError, match="No SMARD filter"):
        filter_id(True)  # ruff: ignore[boolean-positional-value-in-call] - the value under test


def test_find_filters_and_table() -> None:
    """Lookups by text and category; the table as a frame."""
    wind = find_filters("wind")
    assert [f.id for f in wind] == [1225, 4067, 3791, 123, 5097]
    assert [f.id for f in find_filters("wind", "generation")] == [1225, 4067]
    assert find_filters("4169")[0].id == 4169
    with pytest.raises(ValueError, match="Unknown category"):
        find_filters("", "imports")
    table = SMARD.filters("price")
    assert list(table.columns) == ["filter", "name", "name_de", "category", "unit"]
    assert len(table) == 16
    assert str(table["filter"].dtype) == "Int64"
    assert len(filters()) == len(FILTERS)
    assert filters(query="nothing like this").empty


def test_filter_ids_parsing() -> None:
    """Filters come as one, a list or a separated string; duplicates dropped."""
    assert filters_module._filter_ids("4068, Wind onshore;4068") == [4068, 4067]
    assert filters_module._filter_ids([410, "4359"]) == [410, 4359]
    assert filters_module._filter_ids(4068) == [4068]
    with pytest.raises(ValueError, match="No SMARD filter given"):
        filters_module._filter_ids(" , ")
    with pytest.raises(ValueError, match="positive"):
        filters_module._filter_ids(-1)
