"""Fixtures for the Period Compare tests."""

from collections.abc import AsyncGenerator

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.period_compare.const import Kind
from custom_components.period_compare.series import HourlySeries
from homeassistant.components.recorder import Recorder
from homeassistant.core import HomeAssistant

from .builders import BERLIN, local

NOW = local(2026, 5, 20, 14)


@pytest.fixture
def empty_series() -> HourlySeries:
    """Return a series without data."""
    return HourlySeries(Kind.SUM, BERLIN)


@pytest.fixture
async def instance(
    recorder_mock: Recorder, hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> AsyncGenerator[HomeAssistant]:
    """Return a Home Assistant with a recorder, in Germany, at a fixed time."""
    await hass.config.async_update(
        time_zone="Europe/Berlin", currency="EUR", language="en"
    )
    freezer.move_to(NOW.replace(second=10))
    yield hass
