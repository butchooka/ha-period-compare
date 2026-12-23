"""Test the sensors in a running Home Assistant."""

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.period_compare.const import DOMAIN
from homeassistant.components.recorder.statistics import (
    async_list_statistic_ids,
    list_statistic_ids,
    statistics_during_period,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, STATE_UNKNOWN
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.helpers.recorder import get_instance

from .builders import local
from .common import (
    COUNTER,
    counter_entry,
    import_counter,
    import_measurement,
    new_hour,
    setup_entry,
)
from .conftest import NOW


def state(hass: HomeAssistant, key: str) -> float:
    """Return the number a sensor shows."""
    found = hass.states.get(f"sensor.solar_{key}")
    assert found is not None, key
    return float(found.state)


async def test_same_values_as_the_energy_dashboard(instance: HomeAssistant) -> None:
    """Test against the function the energy dashboard uses, over a time change."""
    hass = instance
    await import_counter(
        hass,
        local(2024, 11, 3, 5),
        NOW,
        lambda t: None if t.hour < 5 else (t.month * 1.7 + t.hour * 0.31) / 3,
    )
    await setup_entry(
        hass,
        counter_entry(
            periods=["today", "month_to_date", "last_month", "last_year"],
            comparisons=[],
        ),
    )

    def dashboard(period: str) -> list[float]:
        rows = statistics_during_period(
            hass, local(2025), None, {COUNTER}, period, None, {"change"}
        )[COUNTER]
        return [row["change"] for row in rows]

    run = get_instance(hass).async_add_executor_job
    days = await run(dashboard, "day")
    months = await run(dashboard, "month")
    years = await run(dashboard, "year")
    assert state(hass, "today") == pytest.approx(days[-1], abs=1e-5)
    assert state(hass, "month_to_date") == pytest.approx(months[-1], abs=1e-5)
    assert state(hass, "last_month") == pytest.approx(months[-2], abs=1e-5)
    assert state(hass, "last_year") == pytest.approx(years[0], abs=1e-5)


async def test_no_additional_statistics(
    instance: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Test that the sensors do not end up in the long-term statistics."""
    hass = instance
    await import_counter(hass, local(2025), NOW)
    before = await async_list_statistic_ids(hass)
    await setup_entry(
        hass, counter_entry(periods=["today", "year_to_date"], forecast=True)
    )
    sensors = hass.states.async_all("sensor")
    assert len(sensors) == 9
    assert not [item for item in sensors if "state_class" in item.attributes]

    recorder = get_instance(hass)
    for _ in range(13):
        freezer.tick(timedelta(minutes=5))
        recorder.async_periodic_statistics()
        await recorder.async_block_till_done()
    after = await recorder.async_add_executor_job(list_statistic_ids, hass)
    assert after == before


async def test_attributes(instance: HomeAssistant) -> None:
    """Test names, IDs, units, and the explanation of the values."""
    hass = instance
    await import_counter(hass, local(2025), NOW)
    entry = counter_entry(
        periods=["month_to_date"],
        forecast=True,
        price={"mode": "fixed", "fixed": 0.3},
        targets={"month_to_date": 744},
    )
    await setup_entry(hass, entry)

    value = hass.states.get("sensor.solar_month_to_date")
    assert value.state == "470.0"
    assert value.attributes == {
        "device_class": "energy",
        "friendly_name": "Solar This month",
        "period_start": "2026-05-01T00:00:00+02:00",
        "unit_of_measurement": "kWh",
    }
    reference = hass.states.get("sensor.solar_month_to_date_previous_year")
    assert reference.attributes["reference_start"] == "2025-05-01T00:00:00+02:00"
    assert reference.attributes["reference_end"] == "2025-05-20T14:00:00+02:00"
    percent = hass.states.get("sensor.solar_month_to_date_previous_year_change_percent")
    assert percent.state == "0.0"
    assert percent.attributes["unit_of_measurement"] == "%"
    cost = hass.states.get("sensor.solar_month_to_date_cost")
    assert cost.state == "141.0"
    assert cost.attributes["unit_of_measurement"] == "EUR"
    assert cost.attributes["device_class"] == "monetary"
    forecast = hass.states.get("sensor.solar_month_forecast")
    assert forecast.state == "744.0"
    assert forecast.attributes["factor"] == 1
    assert state(hass, "month_forecast_cost") == pytest.approx(744 * 0.3)
    assert state(hass, "month_to_date_target_percent") == pytest.approx(470 / 7.44)

    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, entry.entry_id), entry.entry_id
    )
    assert device.name == "Solar"
    assert device.entry_type is dr.DeviceEntryType.SERVICE


async def test_entity_ids_do_not_depend_on_the_language(
    instance: HomeAssistant,
) -> None:
    """Test German names with the same IDs."""
    hass = instance
    await hass.config.async_update(language="de")
    await import_counter(hass, local(2025), NOW)
    await setup_entry(hass, counter_entry())
    found = hass.states.get("sensor.solar_year_to_date_previous_year_change")
    assert found.name == "Solar Dieses Jahr, Änderung zum Vorjahr"


async def test_hourly_update(
    instance: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Test that a new hour is added without reading everything again."""
    hass = instance
    total = await import_counter(hass, local(2025), NOW)
    await setup_entry(hass, counter_entry(periods=["today", "yesterday"]))
    assert state(hass, "today") == 14

    changed: list[str] = []
    hass.bus.async_listen(
        "state_changed", lambda event: changed.append(event.data["entity_id"])
    )
    await import_counter(hass, NOW, NOW + timedelta(hours=1), 5, first_sum=total)
    freezer.tick(timedelta(hours=1))
    await new_hour(hass)
    assert state(hass, "today") == 19
    assert state(hass, "today_previous_year") == 15
    # Finished periods do not write a state again.
    assert not [entity_id for entity_id in changed if "yesterday" in entity_id]


async def test_corrected_history(
    instance: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Test that a correction of old statistics shows up after the night."""
    hass = instance
    total = await import_counter(hass, local(2025), NOW)
    await setup_entry(hass, counter_entry(periods=["last_month"], comparisons=[]))
    assert state(hass, "last_month") == 720

    get_instance(hass).async_adjust_statistics(COUNTER, local(2026, 4, 10), 30, "kWh")
    await get_instance(hass).async_block_till_done()
    freezer.move_to(local(2026, 5, 21, 3).replace(second=10))
    await import_counter(hass, NOW, local(2026, 5, 21, 3), first_sum=total + 30)
    await new_hour(hass)
    assert state(hass, "last_month") == 750


async def test_new_year(
    instance: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Test the first hours of a year."""
    hass = instance
    await import_counter(hass, local(2025), local(2027, 1, 1, 1))
    freezer.move_to(local(2027).replace(second=10))
    await setup_entry(hass, counter_entry(periods=["year_to_date", "last_year"]))
    assert state(hass, "year_to_date") == 0
    assert state(hass, "year_to_date_previous_year") == 0
    # A change in percent from zero does not exist.
    found = hass.states.get("sensor.solar_year_to_date_previous_year_change_percent")
    assert found.state == STATE_UNKNOWN
    assert state(hass, "last_year") == 8760

    freezer.tick(timedelta(hours=1))
    await new_hour(hass)
    assert state(hass, "year_to_date") == 1
    assert state(hass, "year_to_date_previous_year_change_percent") == 0


async def test_other_unit(instance: HomeAssistant) -> None:
    """Test statistics in another unit than the sensors."""
    hass = instance
    await import_counter(hass, local(2025), NOW, 1000, unit="Wh")
    await setup_entry(hass, counter_entry(periods=["today"]))
    assert state(hass, "today") == 14


async def test_price_which_starts_later(instance: HomeAssistant) -> None:
    """Test that the money is known as soon as Home Assistant has started."""
    hass = instance
    await import_counter(hass, local(2026, 5), NOW)
    hass.set_state(CoreState.not_running)
    await setup_entry(
        hass,
        counter_entry(
            periods=["month_to_date"],
            comparisons=[],
            price={"mode": "entity", "entity": "input_number.example_price"},
        ),
    )
    found = hass.states.get("sensor.solar_month_to_date_cost")
    assert found is not None
    assert found.state == STATE_UNKNOWN

    hass.states.async_set("input_number.example_price", "0.5")
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state(hass, "month_to_date_cost") == pytest.approx(
        state(hass, "month_to_date") * 0.5
    )


async def test_price_entity(instance: HomeAssistant) -> None:
    """Test a price with history, in cents."""
    hass = instance
    await import_counter(hass, local(2025), NOW)
    await import_measurement(
        hass,
        local(2026, 5, 1),
        NOW,
        lambda t: 20 if t.day < 11 else 40,
        statistic_id="sensor.example_price",
        unit="ct/kWh",
        unit_class=None,
    )
    hass.states.async_set(
        "sensor.example_price", "50", {"unit_of_measurement": "ct/kWh"}
    )
    await setup_entry(
        hass,
        counter_entry(
            periods=["month_to_date"],
            comparisons=[],
            forecast=True,
            price={"mode": "entity", "entity": "sensor.example_price"},
        ),
    )
    cost = 10 * 24 * 0.2 + (9 * 24 + 14) * 0.4
    assert state(hass, "month_to_date_cost") == pytest.approx(cost)
    # The rest of the month is calculated with the current price.
    assert state(hass, "month_forecast_cost") == pytest.approx(cost + (744 - 470) * 0.5)


async def test_new_price_keeps_the_past(instance: HomeAssistant) -> None:
    """Test a tariff change, with a price whose statistics start in between."""
    hass = instance
    await import_counter(hass, local(2025), NOW)
    await import_measurement(
        hass,
        local(2026, 5, 6),
        NOW,
        lambda t: 0.28 if t.day < 16 else 0.35,
        statistic_id="sensor.example_price",
        unit="EUR/kWh",
        unit_class=None,
    )
    hass.states.async_set(
        "sensor.example_price", "0.35", {"unit_of_measurement": "EUR/kWh"}
    )
    await setup_entry(
        hass,
        counter_entry(
            periods=["month_to_date", "last_month"],
            comparisons=[],
            price={"mode": "entity", "entity": "sensor.example_price"},
        ),
    )
    # The first recorded price also counts for the time before.
    assert state(hass, "last_month_cost") == pytest.approx(30 * 24 * 0.28)
    assert state(hass, "month_to_date_cost") == pytest.approx(
        15 * 24 * 0.28 + (4 * 24 + 14) * 0.35
    )


async def test_deselected_sensors_are_removed(instance: HomeAssistant) -> None:
    """Test that only the selected sensors exist."""
    hass = instance
    await import_counter(hass, local(2025), NOW)
    entry = counter_entry(periods=["today", "last_month"])
    await setup_entry(hass, entry)
    registry = er.async_get(hass)
    assert len(er.async_entries_for_config_entry(registry, entry.entry_id)) == 8

    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "periods": ["today"], "outputs": ["change"]}
    )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    entities = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert {entity.entity_id for entity in entities} == {
        "sensor.solar_today",
        "sensor.solar_today_previous_year_change",
    }


async def test_renamed_source(instance: HomeAssistant) -> None:
    """Test changing the entity ID of the source."""
    hass = instance
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor", "test", "1", suggested_object_id="example_energy"
    )
    await import_counter(hass, local(2025), NOW)
    entry = counter_entry(periods=["today"])
    await setup_entry(hass, entry)

    registry.async_update_entity(COUNTER, new_entity_id="sensor.new_name")
    await get_instance(hass).async_block_till_done()
    await hass.async_block_till_done()
    assert entry.data["statistic_id"] == "sensor.new_name"
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert state(hass, "today") == 14


async def test_missing_source(instance: HomeAssistant) -> None:
    """Test a source whose statistics were deleted."""
    hass = instance
    await import_counter(hass, local(2025), NOW)
    entry = counter_entry(periods=["today"])
    await setup_entry(hass, entry)
    issues = ir.async_get(hass)
    issue_id = f"source_missing_{entry.entry_id}"
    assert issues.async_get_issue(DOMAIN, issue_id) is None

    get_instance(hass).async_clear_statistics([COUNTER])
    await get_instance(hass).async_block_till_done()
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.solar_today").state == "unavailable"
    assert issues.async_get_issue(DOMAIN, issue_id) is not None

    await import_counter(hass, local(2025), NOW)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "today") == 14
    assert issues.async_get_issue(DOMAIN, issue_id) is None


async def test_source_with_another_type(instance: HomeAssistant) -> None:
    """Test a counter which became a measurement."""
    hass = instance
    await import_measurement(hass, local(2025), NOW, statistic_id=COUNTER)
    entry = counter_entry()
    await setup_entry(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    issue = ir.async_get(hass).async_get_issue(
        DOMAIN, f"source_incompatible_{entry.entry_id}"
    )
    assert issue is not None


async def test_unload(instance: HomeAssistant) -> None:
    """Test unloading."""
    hass = instance
    await import_counter(hass, local(2025), NOW)
    entry = counter_entry()
    await setup_entry(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
