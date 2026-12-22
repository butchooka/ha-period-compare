"""Sensors of the Period Compare integration."""

from typing import Any, override

from homeassistant.components.sensor import (
    DOMAIN as SENSOR_DOMAIN,
    SensorDeviceClass,
    SensorEntity,
)
from homeassistant.const import MATCH_ALL, PERCENTAGE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_DEVICE_CLASS, CONF_OBJECT_ID, Kind
from .coordinator import PeriodCompareConfigEntry, PeriodCompareCoordinator
from .plan import Metric, SensorPlan

# The coordinator reads the statistics, the sensors only show the result.
PARALLEL_UPDATES = 0

_PERCENT = {Metric.CHANGE_PERCENT, Metric.TARGET_PERCENT}
_MONETARY = {Metric.COST, Metric.FORECAST_COST}

# A difference can be negative. That is fine for these, but not for a battery level.
_DIFFERENCE_CLASSES = {
    SensorDeviceClass.DATA_SIZE,
    SensorDeviceClass.DISTANCE,
    SensorDeviceClass.DURATION,
    SensorDeviceClass.ENERGY,
    SensorDeviceClass.GAS,
    SensorDeviceClass.MONETARY,
    SensorDeviceClass.POWER,
    SensorDeviceClass.PRECIPITATION,
    SensorDeviceClass.VOLUME,
    SensorDeviceClass.WATER,
    SensorDeviceClass.WEIGHT,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PeriodCompareConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the selected sensors and remove those which are not selected any more."""
    coordinator = entry.runtime_data
    sensors = [
        PeriodCompareSensor(coordinator, plan)
        for plan in coordinator.settings.sensors()
    ]
    _remove_deselected(hass, entry, {sensor.unique_id for sensor in sensors})
    async_add_entities(sensors)


@callback
def _remove_deselected(
    hass: HomeAssistant, entry: PeriodCompareConfigEntry, wanted: set[str | None]
) -> None:
    """Remove the registry entries of sensors the options do not ask for."""
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id not in wanted:
            registry.async_remove(entity.entity_id)


class PeriodCompareSensor(CoordinatorEntity[PeriodCompareCoordinator], SensorEntity):
    """One value of a period.

    There is no state class on purpose: the value is calculated from long-term
    statistics, so it does not need statistics of its own.
    """

    _attr_has_entity_name = True
    # The attributes explain the value, they do not need a history.
    _unrecorded_attributes = frozenset({MATCH_ALL})

    def __init__(self, coordinator: PeriodCompareCoordinator, plan: SensorPlan) -> None:
        """Initialize."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._plan = plan
        self._attr_translation_key = plan.key
        self._attr_unique_id = f"{entry.entry_id}_{plan.key}"
        self._attr_device_info = coordinator.device_info
        # The same ID in every language, so examples and templates work everywhere.
        self.entity_id = f"{SENSOR_DOMAIN}.{entry.data[CONF_OBJECT_ID]}_{plan.key}"
        self._set_unit(entry.data[CONF_DEVICE_CLASS])

    def _set_unit(self, device_class_name: str | None) -> None:
        """Set unit, device class, and precision."""
        metric = self._plan.metric
        if metric in _PERCENT:
            self._attr_native_unit_of_measurement = PERCENTAGE
            self._attr_suggested_display_precision = 1
            return
        if metric in _MONETARY:
            self._attr_device_class = SensorDeviceClass.MONETARY
            self._attr_native_unit_of_measurement = (
                self.coordinator.hass.config.currency
            )
            self._attr_suggested_display_precision = 2
            return
        device_class = (
            SensorDeviceClass(device_class_name) if device_class_name else None
        )
        if metric is Metric.CHANGE:
            if device_class is SensorDeviceClass.TEMPERATURE:
                device_class = SensorDeviceClass.TEMPERATURE_DELTA
            elif device_class not in _DIFFERENCE_CLASSES:
                device_class = None
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = self.coordinator.unit
        self._attr_suggested_display_precision = (
            2 if self.coordinator.settings.kind is Kind.SUM else 1
        )

    @property
    @override
    def native_value(self) -> float | None:
        """Return the calculated value."""
        value = self.coordinator.data[self._plan.key].value
        # Enough digits for every unit, without the noise of floating point sums.
        return None if value is None else round(value, 5)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Explain the value."""
        return self.coordinator.data[self._plan.key].attributes
