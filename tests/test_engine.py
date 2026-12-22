"""Test the calculation with artificial data, checked by hand."""

from datetime import date, datetime, timedelta
from typing import Any

import pytest

from custom_components.period_compare.const import Basis, Extra, Kind, Output, Period
from custom_components.period_compare.engine import (
    Calculator,
    PriceSeries,
    Reading,
    cutoff_for,
    earliest_needed,
)
from custom_components.period_compare.plan import Settings
from custom_components.period_compare.series import HourlySeries, HourRow
from custom_components.period_compare.spans import Span

from .builders import BERLIN, build, hours, local


def settings(kind: Kind = Kind.SUM, **options: Any) -> Settings:
    """Return settings with all outputs."""
    return Settings.from_options({"outputs": list(Output), **options}, kind)


def calculate(
    series: HourlySeries,
    now: datetime,
    prices: PriceSeries | None = None,
    /,
    **options: Any,
) -> dict[str, Reading]:
    """Return all readings."""
    return Calculator(settings(series.kind, **options), series, now, prices).run()


def values(readings: dict[str, Reading]) -> dict[str, float | None]:
    """Return only the states."""
    return {
        key: None if reading.value is None else round(reading.value, 6)
        for key, reading in readings.items()
    }


def test_series_total_and_mean() -> None:
    """Test reading a series."""
    series = build(local(2026, 1, 1), local(2026, 1, 3), lambda t: t.day)
    day_one = Span(local(2026, 1, 1), local(2026, 1, 2))
    assert series.total(day_one) == 24
    assert series.mean(Span(local(2026, 1, 1), local(2026, 1, 3))) == 1.5
    assert series.minimum(Span(local(2026, 1, 1), local(2026, 1, 3))) is None
    assert series.days(date(2026, 1, 1), date(2026, 1, 1)) == {date(2026, 1, 1): 24}
    # Before the first data nothing is known, afterwards a missing hour is a zero.
    assert series.total(Span(local(2025, 1, 1), local(2026, 1, 1))) is None
    assert series.total(Span(local(2026, 2, 1), local(2026, 2, 2))) == 0
    assert series.mean(Span(local(2026, 2, 1), local(2026, 2, 2))) is None


def test_series_skips_known_rows() -> None:
    """Test that reading an hour twice does not count it twice."""
    series = build(local(2026, 1, 1), local(2026, 1, 2))
    series.extend([HourRow(local(2026, 1, 1, 23).timestamp(), 5)])
    assert len(series) == 24
    series.extend([HourRow(local(2026, 1, 2).timestamp(), 5)])
    assert series.total(Span(local(2026, 1, 1), local(2026, 1, 3))) == 29


def test_days_with_daylight_saving_time() -> None:
    """Test that a day has 23 or 25 hours when the clocks change."""
    series = build(local(2026, 3, 28), local(2026, 3, 31))
    assert list(series.days(date(2026, 3, 28), date(2026, 3, 30)).values()) == [
        24,
        23,
        24,
    ]
    series = build(local(2026, 10, 24), local(2026, 10, 27))
    assert list(series.days(date(2026, 10, 24), date(2026, 10, 26)).values()) == [
        24,
        25,
        24,
    ]


def test_counter_with_comparisons() -> None:
    """Test a counter which doubled in the current year."""
    now = local(2026, 5, 20, 14)
    series = build(
        local(2024, 1, 1), now, lambda t: {2024: 0.5, 2025: 1, 2026: 2}[t.year]
    )
    result = values(
        calculate(
            series,
            now,
            periods=[Period.MONTH_TO_DATE, Period.LAST_YEAR, Period.YEAR_TO_DATE],
            comparisons=list(Basis),
        )
    )
    hours_in_may = 19 * 24 + 14
    # One hour is missing in both years, because the clocks changed in March.
    hours_until_may = (31 + 28 + 31 + 30) * 24 - 1 + hours_in_may
    assert result == {
        "month_to_date": 2 * hours_in_may,
        "month_to_date_previous_period": 2 * hours_in_may,
        "month_to_date_previous_period_change": 0,
        "month_to_date_previous_period_change_percent": 0,
        "month_to_date_previous_year": hours_in_may,
        "month_to_date_previous_year_change": hours_in_may,
        "month_to_date_previous_year_change_percent": 100,
        "month_to_date_years_average": 0.75 * hours_in_may,
        "month_to_date_years_average_change": 1.25 * hours_in_may,
        "month_to_date_years_average_change_percent": round(1.25 / 0.75 * 100, 6),
        "year_to_date": 2 * hours_until_may,
        "year_to_date_previous_year": hours_until_may,
        "year_to_date_previous_year_change": hours_until_may,
        "year_to_date_previous_year_change_percent": 100,
        # 2024 was a leap year with one more day.
        "year_to_date_years_average": (hours_until_may * 1.5 + 12) / 2,
        "year_to_date_years_average_change": hours_until_may * 1.25 - 6,
        "year_to_date_years_average_change_percent": pytest.approx(
            (hours_until_may * 1.25 - 6) / ((hours_until_may * 1.5 + 12) / 2) * 100
        ),
        "last_year": 8760,
        "last_year_previous_year": 8784 / 2,
        "last_year_previous_year_change": 8760 - 8784 / 2,
        "last_year_previous_year_change_percent": round(
            (8760 / (8784 / 2) - 1) * 100, 6
        ),
        # Only one earlier year is known, that is not an average.
        "last_year_years_average": None,
        "last_year_years_average_change": None,
        "last_year_years_average_change_percent": None,
    }


def test_measurement() -> None:
    """Test a temperature: mean, minimum, and maximum instead of a sum."""
    now = local(2026, 5, 20, 14)
    series = build(
        local(2025, 1, 1),
        now,
        lambda t: 10 + (t.month if t.year == 2026 else 0),
        Kind.MEAN,
    )
    result = calculate(
        series,
        now,
        periods=[Period.LAST_MONTH],
        comparisons=[Basis.PREVIOUS_YEAR],
        # All of these are for counters and must not create a sensor.
        forecast=True,
        price={"mode": "fixed", "fixed": 0.3},
        targets={"last_month": 5},
        extras=[Extra.DAILY_AVERAGE, Extra.HIGHEST_DAY],
    )
    assert values(result) == {
        "last_month": 14,
        "last_month_minimum": 13,
        "last_month_maximum": 15,
        "last_month_previous_year": 10,
        "last_month_previous_year_change": 4,
        "last_month_previous_year_change_percent": 40,
        "last_month_highest_day": 14,
    }


def test_percent_can_be_left_out() -> None:
    """Test a unit without a real zero, for example degrees Celsius."""
    plan = Settings.from_options(
        {
            "periods": ["last_month"],
            "comparisons": ["previous_year"],
            "outputs": list(Output),
        },
        Kind.MEAN,
        percent=False,
    ).sensors()
    assert "last_month_previous_year_change" in [sensor.key for sensor in plan]
    assert "last_month_previous_year_change_percent" not in [s.key for s in plan]


def test_source_which_started_in_between() -> None:
    """Test that a reference with missing days is not used."""
    now = local(2026, 5, 20, 14)
    series = build(local(2025, 3, 10), now)
    result = calculate(
        series,
        now,
        periods=[Period.YEAR_TO_DATE, Period.LAST_YEAR],
        comparisons=[Basis.PREVIOUS_YEAR],
    )
    assert result["year_to_date"].value is not None
    assert "data_complete" not in result["year_to_date"].attributes
    assert result["year_to_date_previous_year"].value is None
    assert result["year_to_date_previous_year_change_percent"].value is None
    # The sum is shown, but marked as incomplete.
    assert result["last_year"].value == len(hours(local(2025, 3, 10), local(2026)))
    assert result["last_year"].attributes["data_complete"] is False
    assert result["last_year"].attributes["data_since"] == "2025-03-10T00:00:00+01:00"


def test_no_data_at_all() -> None:
    """Test a source without any statistics."""
    empty = HourlySeries(Kind.SUM, BERLIN)
    result = calculate(
        empty,
        local(2026, 5, 20, 14),
        periods=list(Period),
        comparisons=list(Basis),
        extras=list(Extra),
        forecast=True,
        price={"mode": "fixed", "fixed": 0.3},
        targets={"year_to_date": 100},
    )
    assert set(values(result).values()) == {None}


def test_gap_in_a_counter() -> None:
    """Test that the energy of a gap is counted in the hour after it."""
    now = local(2026, 1, 3)

    def change(moment: datetime) -> float | None:
        if moment.day == 1 and 5 <= moment.hour < 10:
            return None
        return 6 if moment == local(2026, 1, 1, 10) else 1

    series = build(local(2025, 12, 1), now, change)
    result = values(calculate(series, now, periods=[Period.MONTH_TO_DATE]))
    assert result == {"month_to_date": 48}


def test_last_hour_is_not_written_yet() -> None:
    """Test that period and reference stop at the same hour."""
    now = local(2026, 5, 20, 14)
    series = build(local(2025, 1, 1), now - timedelta(hours=1))
    assert cutoff_for(series, now) == local(2026, 5, 20, 13)
    result = values(
        calculate(
            series, now, periods=[Period.TODAY], comparisons=[Basis.PREVIOUS_PERIOD]
        )
    )
    assert result["today"] == 13
    assert result["today_previous_period"] == 13


def test_offline_source() -> None:
    """Test an inverter which is off since yesterday evening."""
    now = local(2026, 5, 20, 5)
    series = build(local(2025, 1, 1), local(2026, 5, 19, 21))
    result = values(calculate(series, now, periods=[Period.TODAY, Period.YESTERDAY]))
    assert result == {"today": 0, "yesterday": 21}


def test_extras() -> None:
    """Test averages, extremes, and records."""
    now = local(2026, 5, 20, 14)

    def change(moment: datetime) -> float:
        if moment.date() == date(2025, 7, 3):
            return 9
        if moment.date() == date(2026, 5, 4):
            return 3
        if moment.date() == date(2026, 5, 6):
            return 0.5
        # The running day is the highest one, but it is not finished.
        return 5 if moment.date() == now.date() else 1

    series = build(local(2025, 1, 15, 12), now, change)
    result = calculate(
        series,
        now,
        periods=[Period.MONTH_TO_DATE, Period.YEAR_TO_DATE],
        extras=list(Extra),
    )
    total = 18 * 24 + 24 * 3 - 24 + 12 + 14 * 5
    assert result["month_to_date"].value == total
    assert result["month_to_date_daily_average"].value == pytest.approx(
        total / (19 + 14 / 24)
    )
    assert result["month_to_date_highest_day"] == Reading(72, {"date": "2026-05-04"})
    assert result["month_to_date_lowest_day"] == Reading(12, {"date": "2026-05-06"})
    # March has one hour less, February fewer days. May is not finished.
    assert result["year_to_date_lowest_month"] == Reading(672, {"date": "2026-02-01"})
    assert result["year_to_date_highest_month"] == Reading(744, {"date": "2026-01-01"})
    assert result["record_day"] == Reading(216, {"date": "2025-07-03"})
    assert result["record_month"] == Reading(744 + 192, {"date": "2025-07-01"})


def test_extremes_ignore_incomplete_first_day_and_month() -> None:
    """Test that the day and month of the installation are no lowest values."""
    now = local(2026, 5, 20, 14)
    series = build(local(2026, 2, 15, 12), now)
    result = calculate(
        series,
        now,
        periods=[Period.YEAR_TO_DATE],
        extras=[Extra.LOWEST_DAY, Extra.LOWEST_MONTH],
    )
    # The shortest complete day is the one with 23 hours.
    assert result["year_to_date_lowest_day"] == Reading(23, {"date": "2026-03-29"})
    assert result["year_to_date_lowest_month"] == Reading(720, {"date": "2026-04-01"})


def test_target() -> None:
    """Test how much of a target is reached."""
    now = local(2026, 1, 11)
    result = calculate(
        build(local(2026, 1, 1), now),
        now,
        periods=[Period.YEAR_TO_DATE],
        targets={"year_to_date": 960, "month_to_date": 10},
    )
    assert result["year_to_date_target_percent"] == Reading(
        25, {"target": 960, "remaining": 720}
    )
    # The month is not selected, so its target is not used.
    assert "month_to_date_target_percent" not in result


def test_fixed_price() -> None:
    """Test the cost with one price."""
    now = local(2026, 1, 11)
    result = calculate(
        build(local(2025, 1, 1), now),
        now,
        periods=[Period.MONTH_TO_DATE],
        price={"mode": "fixed", "fixed": 0.25},
        forecast=True,
    )
    assert result["month_to_date_cost"].value == 60
    assert result["month_forecast"].value == pytest.approx(744)
    assert result["month_forecast_cost"].value == pytest.approx(186)


def test_price_history() -> None:
    """Test a price which changes during the day."""
    now = local(2026, 1, 3)
    price = PriceSeries(
        current=0.5,
        hourly={
            moment.timestamp(): 0.1 if moment.hour < 12 else 0.3
            for moment in hours(local(2026, 1, 1, 6), local(2026, 1, 2, 12))
        },
    )
    result = calculate(
        build(local(2025, 1, 1), now),
        now,
        price,
        periods=[Period.TODAY, Period.MONTH_TO_DATE],
        price={"mode": "entity", "entity": "sensor.price"},
    )
    # Hours before the first price use the first one, a gap uses the last one.
    assert result["month_to_date_cost"].value == pytest.approx(
        12 * 0.1 + 12 * 0.3 + 12 * 0.1 + 12 * 0.1
    )
    assert result["month_to_date_cost"].attributes["price_history"] is True


def test_price_without_history() -> None:
    """Test a price entity which has no statistics."""
    now = local(2026, 1, 3)
    options = {
        "periods": [Period.MONTH_TO_DATE],
        "price": {"mode": "entity", "entity": "input_number.price"},
    }
    series = build(local(2025, 1, 1), now)
    result = calculate(series, now, PriceSeries(0.5), **options)
    assert result["month_to_date_cost"].value == 24
    assert result["month_to_date_cost"].attributes["price_history"] is False
    result = calculate(series, now, PriceSeries(None), **options)
    assert result["month_to_date_cost"].value is None


def test_earliest_needed() -> None:
    """Test that only the required history is read."""
    now = local(2026, 5, 20, 14)

    def first(**options: Any) -> datetime | None:
        return earliest_needed(settings(**options), now)

    assert first(periods=[Period.TODAY]) == local(2026, 5, 19)
    assert first(
        periods=[Period.LAST_MONTH], comparisons=[Basis.PREVIOUS_PERIOD]
    ) == local(2026, 2, 28)
    assert first(
        periods=[Period.LAST_YEAR], comparisons=[Basis.PREVIOUS_YEAR]
    ) == local(2023, 12, 31)
    assert first(periods=[Period.MONTH_TO_DATE], forecast=True) == local(2025, 4, 30)
    assert first(
        periods=[Period.MONTH_TO_DATE],
        forecast=True,
        changes=[{"date": "2026-02-01"}],
    ) == local(2024, 5, 14)
    assert first(periods=[Period.TODAY], extras=[Extra.RECORD_DAY]) is None
    assert first(periods=[Period.TODAY], comparisons=[Basis.YEARS_AVERAGE]) is None
