"""Understand the unit of a price."""

from homeassistant.components.recorder.statistics import (
    STATISTIC_UNIT_TO_UNIT_CONVERTER,
)

_CENTS = {"ct", "cent", "cents", "c", "¢", "p", "øre", "öre"}


def price_factor(price_unit: str | None, unit: str | None) -> float:
    """Return the factor from a price to the main currency per unit of the source.

    For example, 30 ct/kWh for a source in MWh is a factor of 0.01 x 1000.
    """
    if not price_unit:
        return 1.0
    currency, _, per = (part.strip() for part in price_unit.partition("/"))
    factor = 0.01 if currency.lower() in _CENTS else 1.0
    converter = STATISTIC_UNIT_TO_UNIT_CONVERTER.get(unit)
    if per and per != unit and converter and per in converter.VALID_UNITS:
        factor *= converter.convert(1, unit, per)
    return factor
