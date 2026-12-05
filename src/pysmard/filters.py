"""
The SMARD filter ids: what each series is, in English and German, and its unit.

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

from __future__ import annotations

import unicodedata  # Folds accents (Österreich ~ Osterreich) for lookups.
from dataclasses import dataclass

__all__ = ["FILTERS", "Filter"]

# Units: generation, consumption and their forecasts are energy per interval
# (MWh in the hour, quarter-hour, day, ...); market prices are EUR per MWh.
_MWH = "MWh"
_EUR_MWH = "EUR/MWh"


@dataclass(frozen=True)
class Filter:
    """
    One SMARD series (a "filter" in SMARD's URLs).

    Attributes:
        id (int): The filter id used in the URLs.
        name (str): English name.
        name_de (str): German name, as SMARD labels the series.
        category (str): ``generation``, ``consumption``,
            ``generation_forecast``, ``consumption_forecast`` or ``price``.
        unit (str): ``MWh`` (energy in each interval) or ``EUR/MWh``.
    """

    id: int
    name: str
    name_de: str
    category: str
    unit: str

    @property
    def is_price(self) -> bool:
        """
        Tell whether the series is a wholesale (day-ahead) price.

        Returns:
            bool: ``True`` for the ``price`` category.
        """
        return self.category == "price"


def _f(id_: int, name: str, name_de: str, category: str) -> Filter:
    """
    Build a table entry, with the unit its category implies.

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


def fold(text: str) -> str:
    """
    Fold text for name lookups: lower case, accents and ``ß`` spelled plainly.

    Args:
        text (str): A name or a query.

    Returns:
        str: The folded text (``Österreich`` -> ``osterreich``).
    """
    plain = unicodedata.normalize("NFKD", text.replace("ß", "ss"))
    return "".join(c for c in plain if not unicodedata.combining(c)).casefold()
