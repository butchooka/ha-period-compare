"""The Period Compare integration."""

from homeassistant.const import EVENT_RECORDER_HOURLY_STATISTICS_GENERATED, Platform
from homeassistant.core import (
    CoreState,
    Event,
    HomeAssistant,
    callback,
    valid_entity_id,
)
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.entity_registry import EventEntityRegistryUpdatedData
from homeassistant.helpers.event import async_track_entity_registry_updated_event
from homeassistant.helpers.recorder import async_migration_in_progress
from homeassistant.helpers.start import async_at_started

from .const import CONF_STATISTIC_ID, DOMAIN
from .coordinator import PeriodCompareConfigEntry, PeriodCompareCoordinator

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(
    hass: HomeAssistant, entry: PeriodCompareConfigEntry
) -> None:
    """Set up a comparison from a config entry."""
    if async_migration_in_progress(hass):
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="recorder_not_ready"
        )
    coordinator = PeriodCompareCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    entry.async_on_unload(
        hass.bus.async_listen(
            EVENT_RECORDER_HOURLY_STATISTICS_GENERATED,
            coordinator.async_statistics_generated,
        )
    )
    _follow_source(hass, entry)
    if hass.state is not CoreState.running:
        # The entity with the price can belong to something that starts later.
        async def started(_hass: HomeAssistant) -> None:
            await coordinator.async_request_refresh()

        entry.async_on_unload(async_at_started(hass, started))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(
    hass: HomeAssistant, entry: PeriodCompareConfigEntry
) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


@callback
def _follow_source(hass: HomeAssistant, entry: PeriodCompareConfigEntry) -> None:
    """Keep the source when the user changes its entity ID."""
    statistic_id: str = entry.data[CONF_STATISTIC_ID]
    if not valid_entity_id(statistic_id):
        return

    @callback
    def source_updated(event: Event[EventEntityRegistryUpdatedData]) -> None:
        """Store the new entity ID, the recorder renames the statistics."""
        data = event.data
        if data["action"] == "update" and "entity_id" in data["changes"]:
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_STATISTIC_ID: data["entity_id"]}
            )
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(
        async_track_entity_registry_updated_event(hass, statistic_id, source_updated)
    )
