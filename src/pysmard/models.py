"""The typed record of one SMARD series (:class:`Filter`)."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["Filter"]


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
