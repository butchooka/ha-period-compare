"""Test reading the unit of a price."""

import pytest

from custom_components.period_compare.price import price_factor


@pytest.mark.parametrize(
    ("price_unit", "unit", "factor"),
    [
        ("EUR/kWh", "kWh", 1),
        ("€/kWh", "Wh", 0.001),
        ("ct/kWh", "kWh", 0.01),
        ("EUR/MWh", "kWh", 0.001),
        ("EUR/m³", "L", 0.001),
        ("EUR", "kWh", 1),
        (None, "kWh", 1),
        ("EUR/kWh", None, 1),
        ("EUR/kWh", "m³", 1),
    ],
)
def test_price_factor(price_unit: str | None, unit: str | None, factor: float) -> None:
    """Test units with cents and other quantities."""
    assert price_factor(price_unit, unit) == pytest.approx(factor)
