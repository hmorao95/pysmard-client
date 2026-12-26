"""This module tests :mod:`pysmard.filters`."""

from __future__ import annotations  # For postponed evaluation of annotations

import importlib  # For loading the filters module itself
import logging  # For the level of the captured log

import pytest  # For parametrisation and raises checks

from pysmard import SMARD  # For the client's filter_id method
from pysmard.filters import (
    FILTERS,  # For the filter table
    filter_id,  # For the id lookup
    filters,  # For the table function
    find_filters,  # For the name search
)

# ``pysmard.filters`` is the filters() function, so take the module by name.
filters_module = importlib.import_module("pysmard.filters")


# --------------------------------------------------------------------------- #
# Filters
# --------------------------------------------------------------------------- #
def test_filter_table_checked_against_spec() -> None:
    """This function checks that the spec's disagreements are resolved as documented."""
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
    """This function checks that ids pass through and names match exactly, or as the only match."""
    if expected is None:
        with pytest.raises(ValueError, match="No SMARD filter"):
            filter_id(name)
    else:
        assert filter_id(name) == expected
        assert SMARD.filter_id(name) == expected


def test_filter_id_ambiguous_and_bool() -> None:
    """This function checks that a name shared by several filters, and booleans, are refused."""
    with pytest.raises(ValueError, match="several SMARD filters"):
        filter_id("Photovoltaik")
    with pytest.raises(ValueError, match="No SMARD filter"):
        filter_id(True)  # ruff: ignore[boolean-positional-value-in-call] - the value under test


def test_find_filters_and_table() -> None:
    """This function checks that lookups work by text and category and the table comes as a frame."""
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
    """This function checks that filters come as one, a list or a separated string, with duplicates dropped."""
    assert filters_module._filter_ids("4068, Wind onshore;4068") == [4068, 4067]
    assert filters_module._filter_ids([410, "4359"]) == [410, 4359]
    assert filters_module._filter_ids(4068) == [4068]
    with pytest.raises(ValueError, match="No SMARD filter given"):
        filters_module._filter_ids(" , ")
    with pytest.raises(ValueError, match="positive"):
        filters_module._filter_ids(-1)


# --------------------------------------------------------------------------- #
# Names shared by a measured series and its forecast
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", ["Netzlast", " netzlast ", "NETZLAST"])
def test_netzlast_is_the_measured_load(name: str) -> None:
    """This function checks that the German word for grid load gives the measured series, not the forecast."""
    assert filter_id(name) == 410


@pytest.mark.parametrize(
    "name",
    ["Forecast grid load", "Prognostizierter Stromverbrauch: Netzlast", 411, "411"],
)
def test_forecast_load_has_its_own_names(name: object) -> None:
    """This function checks that the forecast grid load is reached by its full names and its id."""
    assert filter_id(name) == 411


@pytest.mark.parametrize(
    ("name", "ids"),
    [
        ("Gesamt", [410, 122]),
        ("Offshore", [1225, 3791]),
        ("Onshore", [4067, 123]),
        ("Sonstige", [1227, 1228, 715]),
        ("Photovoltaik", [4068, 125, 5097]),
        ("Pumpspeicher", [4070, 4387]),
        ("grid load", [410, 411]),
    ],
)
def test_shared_names_are_refused(name: str, ids: list[int]) -> None:
    """This function checks that a name of several series raises, with every candidate in the message."""
    with pytest.raises(ValueError, match="several SMARD filters") as info:
        filter_id(name)
    for fid in ids:
        assert f"{fid} {FILTERS[fid].name}" in str(info.value)


@pytest.mark.parametrize(
    ("name", "ids"),
    [
        ("Stromverbrauch: Netzlast", [410, 411]),
        ("Erzeugung: Onshore", [4067, 123]),
        ("Erzeugung: Offshore", [1225, 3791]),
        ("generation: total", [410, 122]),
        ("generation: photovoltaics", [4068, 125, 5097]),
    ],
)
def test_part_of_a_forecast_name_is_refused(name: str, ids: list[int]) -> None:
    """This function checks that a text only a forecast's name contains raises when a measured series has the label."""
    assert len(find_filters(name)) == 1
    with pytest.raises(ValueError, match="several SMARD filters") as info:
        filter_id(name)
    for fid in ids:
        assert f"{fid} {FILTERS[fid].name}" in str(info.value)


@pytest.mark.parametrize(
    ("name", "warned"),
    [
        ("Wind und Photovoltaik", True),
        ("wind and photovoltaics", True),
        ("Erzeugung: Wind und Photovoltaik", True),
        ("Forecast generation: wind and photovoltaics", False),
        ("Prognostizierte Erzeugung: Wind und Photovoltaik", False),
        (5097, False),
    ],
)
def test_unnamed_forecast_logs_a_warning(
    caplog: pytest.LogCaptureFixture, name: object, *, warned: bool
) -> None:
    """This function checks that a forecast reached by a text that does not say so is named in a warning."""
    with caplog.at_level(logging.WARNING, logger="pysmard"):
        assert filter_id(name) == 5097
    assert ("is a forecast: filter 5097" in caplog.text) is warned


@pytest.mark.parametrize(
    "both", ["410,Netzlast", ["Netzlast", 410], "netzlast;Gesamt (Netzlast)"]
)
def test_netzlast_next_to_the_load_is_refused(both: object) -> None:
    """This function checks that a call that once gave the load and its forecast does not quietly give the load alone."""
    with pytest.raises(ValueError, match=r"asked for twice.*'410,411'"):
        filters_module._filter_ids(both)
    assert filters_module._filter_ids("Netzlast,411,Netzlast") == [410, 411]


def test_every_name_of_the_table() -> None:
    """This function checks that each full name gives its own series, and a short one never another."""
    for entry in FILTERS.values():
        assert filter_id(entry.name) == entry.id
        assert filter_id(entry.name_de) == entry.id
        short = entry.name_de.split(": ", 1)[-1]
        try:
            found = filter_id(short)
        except ValueError:
            assert len(find_filters(short)) > 1
        else:
            assert found == entry.id or (short, found) == ("Netzlast", 410)
