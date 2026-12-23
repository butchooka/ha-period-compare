"""Test the flows, from choosing the source to the finished sensors."""

from typing import Any

import pytest

from custom_components.period_compare.const import DOMAIN
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.config_entries import SOURCE_USER, ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.loader import async_get_config_flows, async_get_integration

from .builders import local
from .common import (
    COUNTER,
    TEMPERATURE,
    counter_entry,
    import_counter,
    import_measurement,
    setup_entry,
)
from .conftest import NOW


async def start(hass: HomeAssistant) -> ConfigFlowResult:
    """Start a flow."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return result


async def submit(
    hass: HomeAssistant, result: ConfigFlowResult, user_input: dict[str, Any]
) -> ConfigFlowResult:
    """Submit a step."""
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input
    )
    await hass.async_block_till_done()
    return result


def fields(result: ConfigFlowResult) -> list[str]:
    """Return the names of the fields of a form."""
    return [str(key) for key in result["data_schema"].schema]


async def test_not_a_helper(instance: HomeAssistant) -> None:
    """Test it is an integration, a helper would list every single sensor."""
    integration = await async_get_integration(instance, DOMAIN)
    assert integration.integration_type == "service"
    assert DOMAIN not in await async_get_config_flows(instance, type_filter="helper")


async def test_counter(instance: HomeAssistant) -> None:
    """Test the complete setup of a counter."""
    hass = instance
    await import_counter(hass, local(2025), NOW)
    hass.states.async_set(
        COUNTER,
        "12345.6",
        {
            "friendly_name": "Solar energy",
            "unit_of_measurement": "kWh",
            "device_class": "energy",
        },
    )
    result = await submit(hass, await start(hass), {"statistic_id": COUNTER})
    assert result["step_id"] == "periods"
    assert result["description_placeholders"] == {
        "source": "Solar energy",
        "kind": "Counter, the changes are added up",
        "current": "12345.60 kWh",
        "data_since": "2025-01-01",
        "last_month": "720.00 kWh",
        "hint": "",
    }

    result = await submit(hass, result, {"periods": []})
    assert result["errors"] == {"periods": "no_periods"}

    result = await submit(
        hass,
        result,
        {
            "periods": ["last_month", "year_to_date", "billing_year_to_date"],
            "comparisons": ["previous_year"],
            "outputs": ["change_percent"],
        },
    )
    assert result["step_id"] == "extras"
    assert fields(result) == [
        "forecast",
        "changes",
        "extras",
        "billing_year",
        "price",
        "targets",
    ]

    extras = {
        "forecast": True,
        "changes": [{"date": "2025-06-28", "note": "New panels"}],
        "extras": ["record_day"],
        "billing_year": {"month": 10, "day": 1},
        "targets": {"year_to_date": 9000},
    }
    result = await submit(hass, result, {**extras, "price": {"mode": "fixed"}})
    assert result["step_id"] == "extras"
    assert result["errors"] == {"base": "no_price"}

    result = await submit(
        hass, result, {**extras, "price": {"mode": "fixed", "fixed": 0.3}}
    )
    assert result["step_id"] == "preview"
    placeholders = result["description_placeholders"]
    table = placeholders["table"].splitlines()
    assert placeholders["count"] == str(len(table)) == "15"
    assert table[0] == "| Last month | 720.00 kWh |"
    assert table[2] == "| Last month, monetary value | 216.00 EUR |"
    assert "| This year, change from previous year in percent | 0.00 % |" in table

    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Solar energy"
    assert result["data"] == {
        "statistic_id": COUNTER,
        "object_id": "solar_energy",
        "kind": "sum",
        "unit": "kWh",
        "unit_class": "energy",
        "device_class": "energy",
    }
    assert result["options"] == {
        "periods": ["last_month", "year_to_date", "billing_year_to_date"],
        "comparisons": ["previous_year"],
        "outputs": ["change_percent"],
        **extras,
        "price": {"mode": "fixed", "fixed": 0.3},
    }
    assert hass.states.get("sensor.solar_energy_last_month").state == "720.0"
    created = [
        item
        for item in hass.states.async_all("sensor")
        if item.entity_id.startswith("sensor.solar_energy_")
    ]
    assert len(created) == 15


async def test_measurement(instance: HomeAssistant) -> None:
    """Test that a temperature is only offered what makes sense."""
    hass = instance
    await hass.config.async_update(language="de")
    await import_measurement(hass, local(2025), NOW, lambda t: t.year - 2010)
    result = await submit(
        hass, await start(hass), {"statistic_id": TEMPERATURE, "name": "Garten"}
    )
    placeholders = result["description_placeholders"]
    assert placeholders["kind"] == "Messwert, der Mittelwert wird berechnet"
    # There is no entity, only its statistics.
    assert placeholders["source"] == TEMPERATURE
    assert placeholders["current"] == "–"
    assert placeholders["last_month"] == "16,00 °C"
    assert placeholders["data_since"] == "01.01.2025"

    result = await submit(
        hass,
        result,
        {
            "periods": ["today", "last_month"],
            "comparisons": ["previous_year"],
            "outputs": ["change", "change_percent"],
        },
    )
    assert fields(result) == ["extras"]
    options = result["data_schema"].schema["extras"].config["options"]
    assert options == ["highest_day", "lowest_day", "record_day", "record_month"]

    result = await submit(hass, result, {"extras": []})
    assert (
        "| Letzter Monat, Änderung zum Vorjahr | 1,00 °C |"
        in (result["description_placeholders"]["table"])
    )
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    change = hass.states.get("sensor.garten_last_month_previous_year_change")
    assert change.state == "1.0"
    assert change.attributes["device_class"] == "temperature_delta"
    # 16 °C are not 6.7 percent warmer than 15 °C.
    assert not hass.states.get("sensor.garten_last_month_previous_year_change_percent")
    assert hass.states.get("sensor.garten_last_month_minimum").state == "15.0"


async def test_only_single_days(instance: HomeAssistant) -> None:
    """Test that the form only offers what fits the periods."""
    hass = instance
    await import_counter(hass, local(2026, 5, 1), NOW)
    result = await submit(hass, await start(hass), {"statistic_id": COUNTER})
    result = await submit(hass, result, {"periods": ["today"]})
    assert fields(result) == ["extras", "price", "targets"]
    options = result["data_schema"].schema["extras"].config["options"]
    assert options == ["record_day", "record_month"]


async def test_unusable_statistics(instance: HomeAssistant) -> None:
    """Test sources which cannot be compared."""
    hass = instance
    result = await submit(hass, await start(hass), {})
    assert result["errors"] == {"statistic_id": "no_source"}
    result = await submit(hass, result, {"statistic_id": "sensor.unknown"})
    assert result["errors"] == {"statistic_id": "no_statistic"}

    await import_measurement(
        hass,
        local(2026, 5, 1),
        NOW,
        statistic_id="sensor.example_wind",
        unit="°",
        unit_class=None,
        mean_type=StatisticMeanType.CIRCULAR,
    )
    result = await submit(hass, result, {"statistic_id": "sensor.example_wind"})
    assert result["errors"] == {"statistic_id": "unsupported_statistic"}


async def test_already_configured(instance: HomeAssistant) -> None:
    """Test choosing the same source twice."""
    hass = instance
    counter_entry().add_to_hass(hass)
    result = await submit(hass, await start(hass), {"statistic_id": COUNTER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options(instance: HomeAssistant) -> None:
    """Test changing the options."""
    hass = instance
    await import_counter(hass, local(2025), NOW)
    entry = counter_entry(forecast=True, price={"mode": "fixed", "fixed": 0.3})
    await setup_entry(hass, entry)
    assert hass.states.get("sensor.solar_year_forecast")

    options = hass.config_entries.options
    result = await options.async_init(entry.entry_id)
    assert result["step_id"] == "init"
    suggested = {
        str(key): key.description["suggested_value"]
        for key in result["data_schema"].schema
    }
    assert suggested["periods"] == ["year_to_date"]
    result = await options.async_configure(
        result["flow_id"], {"periods": ["today", "month_to_date"], "comparisons": []}
    )
    assert result["step_id"] == "extras"
    result = await options.async_configure(
        result["flow_id"],
        {"forecast": False, "price": {"mode": "none"}, "targets": {}},
    )
    assert result["step_id"] == "preview"
    result = await options.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert sorted(item.entity_id for item in hass.states.async_all("sensor")) == [
        "sensor.solar_month_to_date",
        "sensor.solar_today",
    ]


async def test_options_without_source(instance: HomeAssistant) -> None:
    """Test opening the options after the statistics are gone."""
    hass = instance
    entry = counter_entry()
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "source_missing"


async def test_reconfigure(instance: HomeAssistant) -> None:
    """Test replacing the source after a new device was installed."""
    hass = instance
    await import_counter(hass, local(2025), NOW)
    await import_counter(
        hass, local(2025), NOW, 3000, statistic_id="sensor.new_meter", unit="Wh"
    )
    await import_measurement(hass, local(2025), NOW)
    entry = counter_entry(periods=["today"])
    await setup_entry(hass, entry)

    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await submit(hass, result, {"statistic_id": TEMPERATURE})
    assert result["errors"] == {"statistic_id": "other_kind"}
    result = await submit(hass, result, {"statistic_id": "sensor.new_meter"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    # Same entity, same unit, new source
    found = hass.states.get("sensor.solar_today")
    assert found.state == "42.0"
    assert found.attributes["unit_of_measurement"] == "kWh"


async def test_invalid_change(instance: HomeAssistant) -> None:
    """Test a change without a date."""
    hass = instance
    await import_counter(hass, local(2025), NOW)
    result = await submit(hass, await start(hass), {"statistic_id": COUNTER})
    result = await submit(hass, result, {"periods": ["year_to_date"]})
    with pytest.raises(InvalidData):
        await submit(
            hass,
            result,
            {
                "forecast": True,
                "changes": [{"note": "No date"}],
                "price": {"mode": "none"},
                "targets": {},
            },
        )
