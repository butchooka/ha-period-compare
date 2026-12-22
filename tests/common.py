"""Helpers which write artificial statistics into the recorder."""

from collections.abc import Callable
from datetime import datetime
from typing import Any

from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.period_compare.const import (
    CONF_DEVICE_CLASS,
    CONF_KIND,
    CONF_OBJECT_ID,
    CONF_STATISTIC_ID,
    CONF_UNIT,
    CONF_UNIT_CLASS,
    DOMAIN,
)
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.const import EVENT_RECORDER_HOURLY_STATISTICS_GENERATED
from homeassistant.core import HomeAssistant

from .builders import hours

COUNTER = "sensor.example_energy"
TEMPERATURE = "sensor.example_temperature"


async def import_counter(
    hass: HomeAssistant,
    start: datetime,
    end: datetime,
    change: float | Callable[[datetime], float | None] = 1.0,
    *,
    statistic_id: str = COUNTER,
    unit: str = "kWh",
    first_sum: float = 0.0,
) -> float:
    """Import a counter and return its last sum."""
    total = first_sum
    rows: list[StatisticData] = []
    for moment in hours(start, end):
        value = change(moment) if callable(change) else change
        if value is not None:
            total += value
            rows.append({"start": moment, "state": total, "sum": total})
    metadata: StatisticMetaData = {
        "mean_type": StatisticMeanType.NONE,
        "has_sum": True,
        "name": None,
        "source": "recorder",
        "statistic_id": statistic_id,
        "unit_class": "energy",
        "unit_of_measurement": unit,
    }
    async_import_statistics(hass, metadata, rows)
    await async_wait_recording_done(hass)
    return total


async def import_measurement(
    hass: HomeAssistant,
    start: datetime,
    end: datetime,
    value: float | Callable[[datetime], float] = 10.0,
    *,
    statistic_id: str = TEMPERATURE,
    unit: str = "°C",
    unit_class: str | None = "temperature",
    mean_type: StatisticMeanType = StatisticMeanType.ARITHMETIC,
) -> None:
    """Import a measurement whose minimum and maximum are one off."""
    rows: list[StatisticData] = []
    for moment in hours(start, end):
        mean = value(moment) if callable(value) else value
        rows.append({"start": moment, "mean": mean, "min": mean - 1, "max": mean + 1})
    metadata: StatisticMetaData = {
        "mean_type": mean_type,
        "has_sum": False,
        "name": None,
        "source": "recorder",
        "statistic_id": statistic_id,
        "unit_class": unit_class,
        "unit_of_measurement": unit,
    }
    async_import_statistics(hass, metadata, rows)
    await async_wait_recording_done(hass)


def counter_entry(**options: Any) -> MockConfigEntry:
    """Return a config entry for the counter."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Solar",
        data={
            CONF_STATISTIC_ID: COUNTER,
            CONF_OBJECT_ID: "solar",
            CONF_KIND: "sum",
            CONF_UNIT: "kWh",
            CONF_UNIT_CLASS: "energy",
            CONF_DEVICE_CLASS: "energy",
        },
        options={
            "periods": ["year_to_date"],
            "comparisons": ["previous_year"],
            "outputs": ["reference", "change", "change_percent"],
            **options,
        },
    )


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Add and set up an entry."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def new_hour(hass: HomeAssistant) -> None:
    """Pretend that the recorder has written the statistics of an hour."""
    hass.bus.async_fire(EVENT_RECORDER_HOURLY_STATISTICS_GENERATED)
    await hass.async_block_till_done(wait_background_tasks=True)
