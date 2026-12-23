"""Test which changes of a counter cannot be real."""

from collections.abc import Callable
from datetime import date, datetime

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.period_compare.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.period_compare.jumps import find_jumps
from custom_components.period_compare.spans import Span
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.recorder import get_instance

from .builders import build, hours, local
from .common import COUNTER, counter_entry, import_counter, new_hour, setup_entry
from .conftest import NOW

type Profile = Callable[[datetime], float | None]


def messages(hass: HomeAssistant) -> list[dict[str, str] | None]:
    """Return the placeholders of all messages about jumps."""
    return [
        issue.translation_placeholders
        for (domain, _), issue in ir.async_get(hass).issues.items()
        if domain == "period_compare" and issue.translation_key == "source_jumps"
    ]


def solar(moment: datetime) -> float:
    """Return the energy of small solar panels."""
    return max(0.0, 0.7 - abs(moment.hour - 13) * 0.1) * (0.5 + moment.day / 62)


def with_changes(changes: dict[datetime, float | None]) -> Profile:
    """Return the solar energy with other values in some hours."""
    return lambda moment: changes.get(moment, solar(moment))


def jumps(
    profile: Profile, start: datetime | None = None, limit: float = 50
) -> dict[str, float]:
    """Return the jumps of half a year with readable dates."""
    rows = [
        (moment.timestamp(), change)
        for moment in hours(start or local(2026), local(2026, 7))
        if (change := profile(moment)) is not None
    ]
    found = find_jumps(rows, limit)
    assert list(found) == sorted(found)
    return {
        moment.strftime("%m-%d %H"): found[moment.timestamp()]
        for moment in hours(local(2026), local(2026, 7))
        if moment.timestamp() in found
    }


def test_device_which_loses_its_total() -> None:
    """Test an error of a firmware: the total disappears and comes back later."""
    assert jumps(solar) == {}
    lost = {
        local(2026, 2, 12, 10): 500.0,
        local(2026, 3, 18, 15): -1200.0,
        local(2026, 4, 9, 14): 80.0,
        local(2026, 6, 23, 16): 1150.0,
    }
    assert jumps(with_changes(lost)) == {
        "02-12 10": 500.0,
        "03-18 15": -1200.0,
        "04-09 14": 80.0,
        "06-23 16": 1150.0,
    }


def test_first_hour_after_a_gap() -> None:
    """Test that the energy of a time without data is not lost."""
    gap = dict.fromkeys(hours(local(2026, 3), local(2026, 4, 10)))
    # 40 days with 2 kWh
    assert jumps(with_changes({**gap, local(2026, 4, 10): 80.0})) == {}
    # Impossible even for such a long time
    assert jumps(with_changes({**gap, local(2026, 4, 10): 60000.0})) == {
        "04-10 00": 60000.0
    }


@pytest.mark.parametrize(
    "profile",
    [
        # A car which is charged once a week
        lambda t: 11.0 if t.weekday() == 4 and t.hour in (1, 2, 3) else 0.004,
        # A plug which did nothing until a heater was connected for one evening
        lambda t: 2.0 if (t.month, t.day) == (5, 3) and t.hour > 17 else 0.001,
        # A meter which is read once a month
        lambda t: 350.0 if t.day == 1 and t.hour == 12 else 0.0,
        # A large plant
        lambda t: 180.0 if 8 < t.hour < 17 else 0.1,
        # Nothing to compare with
        lambda t: 900.0 if (t.month, t.day, t.hour) == (2, 2, 2) else 0.0,
        lambda t: None,
        lambda t: 0.0,
    ],
)
def test_unusual_but_possible(profile: Profile) -> None:
    """Test values which must never be left out."""
    assert jumps(profile) == {}


def test_nothing_is_known_about_the_time_before_the_first_hour() -> None:
    """Test a counter whose first change contains everything before."""
    start = local(2026, 1, 1)
    assert jumps(with_changes({start: 5000.0}), start) == {}


def test_series_without_some_hours() -> None:
    """Test totals, days, and months after some hours were left out."""
    first, last = local(2026, 3, 30, 5), local(2026, 4, 2, 7)
    changes = {first: 1000.0, last: -300.0}
    series = build(local(2026, 3, 29), local(2026, 4, 3), lambda t: changes.get(t, 1.0))
    everything = Span(local(2026, 3, 29), local(2026, 4, 3))
    assert series.total(everything) == 119 - 2 + 700
    series.ignore({moment.timestamp(): value for moment, value in changes.items()})
    assert series.total(everything) == 117
    assert series.total(Span(first, last)) == 73
    assert series.days(date(2026, 3, 29), date(2026, 4, 2)) == {
        date(2026, 3, 29): 23,
        date(2026, 3, 30): 23,
        date(2026, 3, 31): 24,
        date(2026, 4, 1): 24,
        date(2026, 4, 2): 23,
    }
    assert series.months(date(2026, 3, 1), date(2026, 4, 30)) == {
        date(2026, 3, 1): 70,
        date(2026, 4, 1): 47,
    }
    series.ignore({})
    assert len(series.ignored) == 2
    series.restore()
    assert not series.ignored
    assert series.total(everything) == 119 - 2 + 700
    assert series.days(date(2026, 3, 30), date(2026, 3, 30)) == {
        date(2026, 3, 30): 1023
    }


@pytest.mark.parametrize(("unit", "factor"), [("kWh", 1), ("Wh", 1000)])
async def test_message(
    instance: HomeAssistant, freezer: FrozenDateTimeFactory, unit: str, factor: float
) -> None:
    """Test that the user learns which hours do not count, until they are corrected."""
    hass = instance
    await hass.config.async_update(language="de")
    jump = local(2026, 4, 10, 16)
    total = await import_counter(
        hass,
        local(2025),
        NOW,
        lambda t: (1234.56 if t == jump else 1.0) * factor,
        unit=unit,
    )
    entry = counter_entry(periods=["last_month"], comparisons=[], extras=["record_day"])
    await setup_entry(hass, entry)

    def value(key: str) -> float:
        return float(hass.states.get(f"sensor.solar_{key}").state)

    assert value("last_month") == 719
    # The day with the end of daylight saving time
    assert value("record_day") == 25
    assert messages(hass) == [
        {
            "name": "Solar",
            "statistic_id": COUNTER,
            "jumps": "- 10.04.2026 16:00: +1234,56 kWh",
        }
    ]
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["ignored_hours"] == {
        "2026-04-10T14:00:00+00:00": pytest.approx(1234.56)
    }

    # A new hour is checked as well.
    freezer.move_to(local(2026, 5, 20, 16).replace(second=10))
    total = await import_counter(
        hass,
        NOW,
        local(2026, 5, 20, 16),
        lambda t: (1.0 if t == NOW else -900.0) * factor,
        unit=unit,
        first_sum=total,
    )
    await new_hour(hass)
    assert len(entry.runtime_data.ignored_hours) == 2

    for moment, change in ((jump, -1234.56), (local(2026, 5, 20, 15), 900.0)):
        get_instance(hass).async_adjust_statistics(COUNTER, moment, change, "kWh")
    await get_instance(hass).async_block_till_done()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert value("last_month") == pytest.approx(719)
    assert not messages(hass)


async def test_hint_during_the_setup(instance: HomeAssistant) -> None:
    """Test that the form lists the jumps of the selected source."""
    hass = instance
    changes = {local(2026, month, 2, 3): 100.0 * month for month in range(1, 5)}
    changes |= {local(2025, month, 2, 3): -70.0 for month in (10, 11)}
    await import_counter(hass, local(2025), NOW, lambda t: changes.get(t, 1.0))
    result = await hass.config_entries.flow.async_init(
        "period_compare", context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"statistic_id": COUNTER}
    )
    placeholders = result["description_placeholders"]
    assert placeholders["last_month"] == "719.00 kWh"
    assert placeholders["hint"] == (
        "\n\n**Jumps in the statistics:** These changes cannot be real and do not "
        "count.\n\n"
        "- 2026-04-02 03:00: +400.00 kWh\n"
        "- 2026-03-02 03:00: +300.00 kWh\n"
        "- 2026-02-02 03:00: +200.00 kWh\n"
        "- 2026-01-02 03:00: +100.00 kWh\n"
        "- 2025-11-02 03:00: -70.00 kWh\n"
        "- …"
    )

    # Maybe they are correct after all.
    assert "count_jumps" in result["data_schema"].schema
    extras = {"price": {"mode": "none"}, "targets": {}}
    for step in ({"periods": ["last_month"], "count_jumps": True}, extras, {}):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], step)
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.options["count_jumps"] is True
    state = hass.states.get("sensor.sensor_example_energy_last_month")
    assert state is not None
    assert state.state == "1119.0"
    assert not messages(hass)

    # The answer can be changed later.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["description_placeholders"]["last_month"] == "1119.00 kWh"
    for step in ({"periods": ["last_month"], "count_jumps": False}, extras, {}):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], step
        )
    await hass.async_block_till_done()
    state = hass.states.get("sensor.sensor_example_energy_last_month")
    assert state is not None
    assert state.state == "719.0"
    assert len(messages(hass)) == 1
