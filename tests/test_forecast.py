"""Test the forecast, especially after a change of the installation."""

from datetime import date, datetime

import pytest

from custom_components.period_compare.forecast import make_forecast, shift_same_weekday
from custom_components.period_compare.series import HourlySeries
from custom_components.period_compare.spans import Span

from .builders import build, hours, local


def year(number: int) -> Span:
    """Return a calendar year."""
    return Span(local(number), local(number + 1))


def solar(moment: datetime) -> float:
    """Return a yearly curve, eleven times higher in summer than in winter."""
    return 6 - 5 * abs(moment.month - 6.5) / 5.5


def total(start: datetime, end: datetime) -> float:
    """Return the sum of the yearly curve."""
    return sum(solar(moment) for moment in hours(start, end))


def test_formula_without_a_change() -> None:
    """Test: so far + rest of last year x (so far / last year to the same day)."""
    now = local(2026, 5, 20, 14)
    series = build(
        local(2025, 1, 1), now, lambda t: solar(t) * (1.2 if t.year == 2026 else 1)
    )
    result = make_forecast(series, year(2026), now)
    so_far = 1.2 * total(local(2025), local(2025, 5, 20, 14))
    rest = total(local(2025, 5, 20, 14), local(2026))
    assert result.so_far == pytest.approx(so_far)
    assert result.reference_rest == pytest.approx(rest)
    assert result.factor == pytest.approx(1.2)
    assert result.value == pytest.approx(so_far + rest * 1.2)
    assert result.change_date is None


def test_first_days_use_two_weeks() -> None:
    """Test that a single bad day in January does not decide about the year."""
    now = local(2026, 1, 3)

    def change(moment: datetime) -> float:
        return 0.1 if moment.year == 2026 else 1

    result = make_forecast(build(local(2024, 12, 1), now, change), year(2026), now)
    # Twelve normal days in December and two bad ones
    assert result.factor == pytest.approx((12 + 0.2) / 14)
    assert result.factor_days == 14


def test_change_in_the_running_year() -> None:
    """Test new panels in summer: only the days after the change count."""
    change = date(2026, 6, 28)
    now = local(2026, 9, 1)

    def value(moment: datetime) -> float:
        return solar(moment) * (2 if moment.date() >= change else 1)

    series = build(local(2025, 1, 1), now, value)
    rest = total(local(2025, 9, 1), local(2026))
    naive = make_forecast(series, year(2026), now)
    result = make_forecast(series, year(2026), now, [change])
    assert result.factor == pytest.approx(2)
    assert result.value == pytest.approx(naive.so_far + 2 * rest)
    assert result.change_date == change
    # Without the date the first half of the year pulls the factor down.
    assert naive.factor < 1.5


def test_year_after_the_change() -> None:
    """Test that the previous year is split at the date of the change."""
    change = date(2026, 6, 28)
    now = local(2027, 3, 1)

    def value(moment: datetime) -> float:
        return solar(moment) * (2 if moment.date() >= change else 1)

    series = build(local(2025, 1, 1), now, value)
    result = make_forecast(series, year(2027), now, [change])
    # All of 2027 runs with the new panels.
    assert result.value == pytest.approx(2 * total(local(2027), local(2028)))
    # The usual formula doubles the second half of the year once more.
    naive = make_forecast(series, year(2027), now)
    assert naive.value > 1.3 * result.value


def test_two_changes() -> None:
    """Test a factor which was never measured directly."""
    first, second = date(2025, 6, 1), date(2025, 11, 1)
    now = local(2026, 3, 1)

    def value(moment: datetime) -> float:
        day = moment.date()
        return solar(moment) * (1 if day < first else 2 if day < second else 3)

    series = build(local(2024, 1, 1), now, value)
    result = make_forecast(series, year(2026), now, [second, first])
    assert result.value == pytest.approx(3 * total(local(2026), local(2027)))


def test_change_is_too_recent() -> None:
    """Test that a few days are not enough to judge a new installation."""
    series = build(local(2025, 1, 1), local(2026, 7, 2), solar)
    result = make_forecast(series, year(2026), local(2026, 7, 2), [date(2026, 6, 28)])
    assert result.value is None
    assert result.reason == "change_too_recent"


def test_change_in_the_future_is_ignored() -> None:
    """Test a planned change."""
    now = local(2026, 5, 1)
    series = build(local(2025, 1, 1), now, solar)
    planned = make_forecast(series, year(2026), now, [date(2026, 6, 1)])
    assert planned == make_forecast(series, year(2026), now)


def test_old_change_makes_no_difference() -> None:
    """Test a change which happened before the previous year."""
    now = local(2026, 5, 1)
    series = build(
        local(2024, 1, 1), now, lambda t: solar(t) * (1.1 if t.year == 2026 else 1)
    )
    result = make_forecast(series, year(2026), now, [date(2024, 6, 1)])
    assert result.value == pytest.approx(make_forecast(series, year(2026), now).value)
    assert result.change_date is None


@pytest.mark.parametrize("start", [local(2025, 9, 1), local(2026, 1, 1)])
def test_no_previous_year(start: datetime) -> None:
    """Test that there is no forecast without a complete reference."""
    now = local(2026, 5, 1)
    result = make_forecast(build(start, now), year(2026), now)
    assert result.value is None
    assert result.reason == "no_previous_year"
    assert result.so_far is not None


def test_source_started_in_the_running_period() -> None:
    """Test that the part before the first data is not ignored silently."""
    now = local(2026, 5, 1)
    result = make_forecast(build(local(2026, 2, 1), now), year(2026), now)
    assert result.value is None
    assert result.reason == "period_incomplete"


def test_reference_started_before_the_same_day() -> None:
    """Test a source installed last spring: the rest of last year is complete."""
    now = local(2026, 6, 1)
    series = build(
        local(2025, 4, 1), now, lambda t: solar(t) * (1.5 if t.year == 2026 else 1)
    )
    result = make_forecast(series, year(2026), now)
    assert result.factor == pytest.approx(1.5)
    assert result.factor_days == 61


def test_end_of_the_period() -> None:
    """Test the last hour: nothing is left to forecast."""
    series = build(local(2025, 1, 1), local(2026, 1, 1))
    result = make_forecast(series, year(2025), local(2026, 1, 1))
    assert result.value == result.so_far == 8760


def test_week_keeps_the_weekday() -> None:
    """Test that a Monday is compared with a Monday."""
    now = local(2026, 5, 20)

    def value(moment: datetime) -> float:
        return 5 if moment.weekday() >= 5 else 1

    week = Span(local(2026, 5, 18), local(2026, 5, 25))
    series = build(local(2025, 1, 1), now, value)
    result = make_forecast(series, week, now, shift=shift_same_weekday)
    assert result.value == pytest.approx(24 * (5 * 1 + 2 * 5))


def test_nothing_to_compare_with() -> None:
    """Test a reference of zero."""
    now = local(2026, 5, 1)
    series = build(local(2025, 1, 1), now, lambda t: int(t.year == 2026))
    result = make_forecast(series, year(2026), now)
    assert result.value is None


def test_empty_series(empty_series: HourlySeries) -> None:
    """Test a source without data."""
    result = make_forecast(empty_series, year(2026), local(2026, 5, 1))
    assert result.value is None
    assert result.reason == "period_incomplete"
