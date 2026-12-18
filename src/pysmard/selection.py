"""This module lists the regions and resolutions SMARD serves, and checks those arguments."""

from __future__ import annotations  # For postponed evaluation of annotations

#: Resolutions SMARD serves, finest first.
RESOLUTIONS = ("quarterhour", "hour", "day", "week", "month", "year")

#: Regions SMARD serves: countries, control areas and market areas.
REGIONS: dict[str, str] = {
    "DE": "Germany",
    "AT": "Austria",
    "LU": "Luxembourg",
    "DE-LU": "Market area DE/LU (from 2018-10-01)",
    "DE-AT-LU": "Market area DE/AT/LU (until 2018-09-30)",
    "50Hertz": "Control area 50Hertz (DE)",
    "Amprion": "Control area Amprion (DE)",
    "TenneT": "Control area TenneT (DE)",
    "TransnetBW": "Control area TransnetBW (DE)",
    "APG": "Control area APG (AT)",
    "Creos": "Control area Creos (LU)",
}


# --------------------------------------------------------------------------- #
# Argument parsing
# --------------------------------------------------------------------------- #
def _region(value: object) -> str:
    """
    This function checks a region code, accepting any capitalisation.

    Args:
        value (object): Such as ``"DE"``, ``"de-lu"`` or ``"tennet"``.

    Returns:
        str: The code as SMARD spells it.

    Raises:
        ValueError: If SMARD has no such region.
    """
    text = str(value).strip()
    for code in REGIONS:
        if code.casefold() == text.casefold():
            return code
    msg = f"Unknown SMARD region {text!r}; use one of {', '.join(REGIONS)}."
    raise ValueError(msg)


def _resolution(value: object) -> str:
    """
    This function checks a resolution.

    Args:
        value (object): Such as ``"hour"``; ``"quarter-hour"`` and
            ``"15min"`` mean ``quarterhour``.

    Returns:
        str: The resolution as SMARD spells it.

    Raises:
        ValueError: If SMARD has no such resolution.
    """
    text = str(value).strip().lower().replace("-", "").replace("_", "")
    text = {"15min": "quarterhour", "hourly": "hour", "daily": "day"}.get(text, text)
    if text not in RESOLUTIONS:
        msg = (
            f"Unknown SMARD resolution {value!r}; use one of {', '.join(RESOLUTIONS)}."
        )
        raise ValueError(msg)
    return text
