"""
This module lists the SMARD filter ids: what each series is, in English and German, and its unit.

The table (:data:`FILTERS`) and its lookups by id or name (:func:`find_filters`,
:func:`filter_id`, :func:`filters`). No HTTP.

SMARD publishes no list of its ids. This table follows the community OpenAPI
description (https://github.com/bundesAPI/smard-api, ``openapi.yaml``, read
2026-12-05), checked against the live service on 2026-12-05. Where the two
disagree the service wins:

* The spec's description lists ``125`` as the photovoltaics forecast, its enum
  lists ``126`` instead. ``125`` is the forecast (its hourly values track
  measured photovoltaics, filter ``4068``); ``126`` answers with large negative
  numbers that are no photovoltaics forecast, so it is not in the table.
* The spec names both ``257`` and ``258`` "Polen". ``258`` is Sweden 4 (SE4):
  its hourly prices follow Denmark 2 almost exactly, and other SMARD clients
  label it so. ``257`` is Poland.
* ``411`` (the grid-load forecast) is not in the spec; the service answers it
  and its values sit next to the measured grid load (``410``).

Any other integer id can still be fetched: it simply has no name and no unit.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import re  # For splitting filter lists
import unicodedata  # For folding accents (Österreich ~ Osterreich) in lookups
from collections.abc import Iterable  # For telling one filter from several

import pandas as pd  # For the filter table frame

# Shared plumbing of the wrappers (logging, throttle, retries, CLI, frames).
from wrapkit.log import package_logger  # For the warning about unnamed forecasts

from pysmard.models import Filter  # For the filter record

__all__ = ["FILTERS", "Filter", "filter_id", "filters", "find_filters"]

_log = package_logger("pysmard")

# Units: generation, consumption and their forecasts are energy per interval
# (MWh in the hour, quarter-hour, day, ...); market prices are EUR per MWh.
_MWH = "MWh"
_EUR_MWH = "EUR/MWh"


def _f(id_: int, name: str, name_de: str, category: str) -> Filter:
    """
    This function builds a table entry, with the unit its category implies.

    Args:
        id_ (int): Filter id.
        name (str): English name.
        name_de (str): German name.
        category (str): The category.

    Returns:
        Filter: The entry.
    """
    unit = _EUR_MWH if category == "price" else _MWH
    return Filter(id_, name, name_de, category, unit)


_GEN = "generation"
_CONS = "consumption"
_GEN_FC = "generation_forecast"
_CONS_FC = "consumption_forecast"
_PRICE = "price"

#: Every known filter, by id.
FILTERS: dict[int, Filter] = {
    f.id: f
    for f in (
        # Actual generation, "Stromerzeugung"
        _f(1223, "Lignite", "Stromerzeugung: Braunkohle", _GEN),
        _f(1224, "Nuclear", "Stromerzeugung: Kernenergie", _GEN),
        _f(1225, "Wind offshore", "Stromerzeugung: Wind Offshore", _GEN),
        _f(1226, "Hydropower", "Stromerzeugung: Wasserkraft", _GEN),
        _f(1227, "Other conventional", "Stromerzeugung: Sonstige Konventionelle", _GEN),
        _f(1228, "Other renewables", "Stromerzeugung: Sonstige Erneuerbare", _GEN),
        _f(4066, "Biomass", "Stromerzeugung: Biomasse", _GEN),
        _f(4067, "Wind onshore", "Stromerzeugung: Wind Onshore", _GEN),
        _f(4068, "Photovoltaics", "Stromerzeugung: Photovoltaik", _GEN),
        _f(4069, "Hard coal", "Stromerzeugung: Steinkohle", _GEN),
        _f(4070, "Pumped storage", "Stromerzeugung: Pumpspeicher", _GEN),
        _f(4071, "Natural gas", "Stromerzeugung: Erdgas", _GEN),
        # Consumption, "Stromverbrauch"
        _f(410, "Total (grid load)", "Stromverbrauch: Gesamt (Netzlast)", _CONS),
        _f(4359, "Residual load", "Stromverbrauch: Residuallast", _CONS),
        _f(4387, "Pumped storage consumption", "Stromverbrauch: Pumpspeicher", _CONS),
        # Forecasts, "Prognosen"
        _f(
            411,
            "Forecast grid load",
            "Prognostizierter Stromverbrauch: Netzlast",
            _CONS_FC,
        ),
        _f(
            122,
            "Forecast generation: total",
            "Prognostizierte Erzeugung: Gesamt",
            _GEN_FC,
        ),
        _f(
            3791,
            "Forecast generation: wind offshore",
            "Prognostizierte Erzeugung: Offshore",
            _GEN_FC,
        ),
        _f(
            123,
            "Forecast generation: wind onshore",
            "Prognostizierte Erzeugung: Onshore",
            _GEN_FC,
        ),
        _f(
            125,
            "Forecast generation: photovoltaics",
            "Prognostizierte Erzeugung: Photovoltaik",
            _GEN_FC,
        ),
        _f(
            715,
            "Forecast generation: other",
            "Prognostizierte Erzeugung: Sonstige",
            _GEN_FC,
        ),
        _f(
            5097,
            "Forecast generation: wind and photovoltaics",
            "Prognostizierte Erzeugung: Wind und Photovoltaik",
            _GEN_FC,
        ),
        # Day-ahead market prices, "Großhandelspreise": licensing under review
        _f(
            4169,
            "Price: Germany/Luxembourg",
            "Marktpreis: Deutschland/Luxemburg",
            _PRICE,
        ),
        _f(
            5078,
            "Price: neighbours of DE/LU (average)",
            "Marktpreis: Anrainer DE/LU",
            _PRICE,
        ),
        _f(4996, "Price: Belgium", "Marktpreis: Belgien", _PRICE),
        _f(4997, "Price: Norway 2", "Marktpreis: Norwegen 2", _PRICE),
        _f(4170, "Price: Austria", "Marktpreis: Österreich", _PRICE),
        _f(252, "Price: Denmark 1", "Marktpreis: Dänemark 1", _PRICE),
        _f(253, "Price: Denmark 2", "Marktpreis: Dänemark 2", _PRICE),
        _f(254, "Price: France", "Marktpreis: Frankreich", _PRICE),
        _f(255, "Price: Italy (North)", "Marktpreis: Italien (Nord)", _PRICE),
        _f(256, "Price: Netherlands", "Marktpreis: Niederlande", _PRICE),
        _f(257, "Price: Poland", "Marktpreis: Polen", _PRICE),
        _f(258, "Price: Sweden 4", "Marktpreis: Schweden 4", _PRICE),
        _f(259, "Price: Switzerland", "Marktpreis: Schweiz", _PRICE),
        _f(260, "Price: Slovenia", "Marktpreis: Slowenien", _PRICE),
        _f(261, "Price: Czechia", "Marktpreis: Tschechien", _PRICE),
        _f(262, "Price: Hungary", "Marktpreis: Ungarn", _PRICE),
    )
}


#: The measured grid load and its forecast.
LOAD, LOAD_FORECAST = 410, 411

# Everyday names, folded, that the table spells differently. SMARD labels the
# measured load "Gesamt (Netzlast)" and the forecast "Netzlast", under the
# heading "Prognostizierter Stromverbrauch"; without its heading the word means
# the measured load.
_EVERYDAY_NAMES = {"netzlast": LOAD}


def fold(text: str) -> str:
    """
    This function folds text for name lookups: lower case, accents and ``ß`` spelled plainly.

    Args:
        text (str): A name or a query.

    Returns:
        str: The folded text (``Österreich`` -> ``osterreich``).
    """
    plain = unicodedata.normalize("NFKD", text.replace("ß", "ss"))
    return "".join(c for c in plain if not unicodedata.combining(c)).casefold()


# --------------------------------------------------------------------------- #
# Filters
# --------------------------------------------------------------------------- #
_CATEGORIES = (
    "generation",
    "consumption",
    "generation_forecast",
    "consumption_forecast",
    "price",
)


def find_filters(query: str = "", category: str | None = None) -> list[Filter]:
    """
    This function looks filters up by part of their English or German name, or by id.

    Matching ignores case and accents (``osterreich`` finds ``Österreich``).

    Args:
        query (str): Text to look for; ``""`` for all.
        category (str | None): Keep one category only: ``generation``,
            ``consumption``, ``generation_forecast``,
            ``consumption_forecast`` or ``price``.

    Returns:
        list[Filter]: The matches, in table order.

    Raises:
        ValueError: If ``category`` is not one of the above.
    """
    if category is not None and category not in _CATEGORIES:
        msg = f"Unknown category {category!r}; use one of {', '.join(_CATEGORIES)}."
        raise ValueError(msg)
    needle = fold(str(query).strip())
    return [
        f
        for f in FILTERS.values()
        if (category is None or f.category == category)
        and (needle in fold(f.name) or needle in fold(f.name_de) or needle == str(f.id))
    ]


def _unsaid_forecast(found: list[Filter], needle: str) -> bool:
    """
    This function tells whether a text stands for one forecast without saying that it is one.

    Args:
        found (list[Filter]): The filters whose name contains the text.
        needle (str): The text, folded.

    Returns:
        bool: ``True`` for ``"wind und photovoltaik"`` (5097), ``False`` for a
        full name such as ``"forecast grid load"``.
    """
    return (
        len(found) == 1
        and found[0].category.endswith("_forecast")
        and "forecast" not in needle
        and "prognos" not in needle
    )


def filter_id(name: object) -> int:
    """
    This function returns the id of a filter given by id, or by English or German name.

    A name matches exactly (ignoring case and accents) or, failing that, as
    the only filter whose name contains it. ``"Netzlast"`` is the measured grid
    load (410); its forecast (411) is ``"Forecast grid load"``. A text that
    stands for a forecast without saying so, such as ``"Wind und
    Photovoltaik"`` (5097), logs a warning.

    Args:
        name (object): An id (``4068``, ``"4068"``) or a name
            (``"Photovoltaics"``, ``"Photovoltaik"``, ``"wind onshore"``).

    Returns:
        int: The id. An integer id not in :data:`FILTERS` is returned as is.

    Raises:
        ValueError: If the name matches no filter, or several.
    """
    if isinstance(name, int) and not isinstance(name, bool):
        return name
    text = str(name).strip()
    if text.isdigit():
        return int(text)
    needle = fold(text)
    if needle in _EVERYDAY_NAMES:
        return _EVERYDAY_NAMES[needle]
    # A part of a name is no exact match, not even all that follows the heading:
    # "Onshore" is the forecast's label, and part of the measured series' one.
    exact = [f for f in FILTERS.values() if needle in {fold(f.name), fold(f.name_de)}]
    found = exact or find_filters(text)
    if _unsaid_forecast(found, needle):
        # "Erzeugung: Onshore" is part of the forecast's name only: the measured
        # series is "Stromerzeugung: Wind Onshore". Look for the label alone.
        found = find_filters(text.rsplit(":", 1)[-1])
    if len(found) == 1:
        if _unsaid_forecast(found, needle):
            _log.warning(
                "%r is a forecast: filter %s, %s.", text, found[0].id, found[0].name
            )
        return found[0].id
    if not found:
        msg = f"No SMARD filter is called {text!r}; see pysmard.filters() or `smard filters`."
        raise ValueError(msg)
    names = "; ".join(f"{f.id} {f.name}" for f in found)
    msg = f"{text!r} matches several SMARD filters ({names}); give the id."
    raise ValueError(msg)


def filters(category: str | None = None, query: str = "") -> pd.DataFrame:
    """
    This function returns the filter table, optionally one category or a name search only.

    Args:
        category (str | None): Keep one category only (see
            :func:`find_filters`).
        query (str): Keep the filters whose name contains this text.

    Returns:
        pd.DataFrame: ``filter``, ``name``, ``name_de``, ``category`` and
        ``unit``, one row per filter.
    """
    rows = [
        {
            "filter": f.id,
            "name": f.name,
            "name_de": f.name_de,
            "category": f.category,
            "unit": f.unit,
        }
        for f in find_filters(query, category)
    ]
    frame = pd.DataFrame(
        rows, columns=["filter", "name", "name_de", "category", "unit"]
    )
    frame["filter"] = frame["filter"].astype("Int64")
    for col in ("name", "name_de", "category", "unit"):
        frame[col] = frame[col].astype("string")
    return frame


def _filter_ids(values: object) -> list[int]:
    """
    This function parses filters: one id or name, a ``,``/``;``-separated string, or a list.

    Duplicates are dropped, keeping the first.

    Args:
        values (object): The argument.

    Returns:
        list[int]: The distinct ids in order.

    Raises:
        ValueError: If no filter is given, one cannot be resolved, or
            ``"Netzlast"`` stands next to another name or the id of the
            measured load: up to version 0.1.0 that asked for two series.
    """
    if isinstance(values, str):
        items: Iterable[object] = re.split(r"[,;]", values)
    elif isinstance(values, Iterable):
        items = values
    else:
        items = [values]
    given = [v for v in items if str(v).strip()]
    if not given:
        msg = "No SMARD filter given."
        raise ValueError(msg)
    found = [filter_id(v) for v in given]
    everyday = [v for v in given if fold(str(v).strip()) in _EVERYDAY_NAMES]
    if everyday and found.count(LOAD) > len(everyday):
        msg = (
            f"{everyday[0]!r} is the measured grid load ({LOAD}), which is asked for "
            f"twice. Up to version 0.1.0 the name gave the forecast: ask for "
            f"'{LOAD},{LOAD_FORECAST}' to get both."
        )
        raise ValueError(msg)
    ids = list(dict.fromkeys(found))
    bad = [i for i in ids if i <= 0]
    if bad:
        msg = f"SMARD filter ids are positive integers, got {bad!r}."
        raise ValueError(msg)
    return ids
