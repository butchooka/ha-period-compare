"""Diagnostics of the Period Compare integration."""

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import PeriodCompareConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PeriodCompareConfigEntry
) -> dict[str, Any]:
    """Return the settings and the last result."""
    coordinator = entry.runtime_data
    return {
        "data": dict(entry.data),
        "options": dict(entry.options),
        "last_update_success": coordinator.last_update_success,
        "ignored_hours": coordinator.ignored_hours,
        "readings": {key: asdict(item) for key, item in coordinator.data.items()},
    }
