"""This module defines the typed record of one SMARD series (:class:`Filter`)."""

from __future__ import annotations  # For postponed evaluation of annotations

from dataclasses import dataclass  # For the immutable Filter record

__all__ = ["Filter"]


@dataclass(frozen=True)
class Filter:
    """
    This class is one SMARD series (a "filter" in SMARD's URLs).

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
        This method tells whether the series is a wholesale (day-ahead) price.

        Returns:
            bool: ``True`` for the ``price`` category.
        """
        return self.category == "price"
