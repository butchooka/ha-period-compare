"""Test the calendar arithmetic."""

from datetime import datetime

import pytest

from custom_components.period_compare.const import Basis, Period
from custom_components.period_compare.spans import (
    BillingStart,
    Clock,
    Span,
    current_span,
    full_span,
    previous_period_span,
    previous_year_span,
    reference_spans,
    shift_months,
    shift_years,
)

from .builders import local


def clock(moment: datetime, billing: BillingStart | None = None) -> Clock:
    """Return a clock which stands at a full hour."""
    return Clock(moment, moment, billing or BillingStart())


@pytest.mark.parametrize(
    ("moment", "months", "expected"),
    [
        (local(2026, 5, 17, 9), -1, local(2026, 4, 17, 9)),
        (local(2026, 1, 17, 9), -1, local(2025, 12, 17, 9)),
        (local(2026, 12, 17, 9), 1, local(2027, 1, 17, 9)),
        # No 31st: everything until the end of the shorter month.
        (local(2026, 3, 31, 9), -1, local(2026, 3, 1)),
        (local(2026, 12, 31, 9), -1, local(2026, 12, 1)),
        (local(2024, 2, 29, 9), -12, local(2023, 3, 1)),
        (local(2024, 2, 29, 9), -48, local(2020, 2, 29, 9)),
    ],
)
def test_shift_months(moment: datetime, months: int, expected: datetime) -> None:
    """Test moving by months, with days which do not exist."""
    assert shift_months(moment, months) == expected


NOW = local(2026, 5, 20, 14)  # A Wednesday


@pytest.mark.parametrize(
    ("period", "start", "end"),
    [
        (Period.TODAY, local(2026, 5, 20), NOW),
        (Period.YESTERDAY, local(2026, 5, 19), local(2026, 5, 20)),
        (Period.WEEK_TO_DATE, local(2026, 5, 18), NOW),
        (Period.LAST_WEEK, local(2026, 5, 11), local(2026, 5, 18)),
        (Period.MONTH_TO_DATE, local(2026, 5, 1), NOW),
        (Period.LAST_MONTH, local(2026, 4, 1), local(2026, 5, 1)),
        (Period.QUARTER_TO_DATE, local(2026, 4, 1), NOW),
        (Period.LAST_QUARTER, local(2026, 1, 1), local(2026, 4, 1)),
        (Period.YEAR_TO_DATE, local(2026, 1, 1), NOW),
        (Period.LAST_YEAR, local(2025, 1, 1), local(2026, 1, 1)),
        (Period.LAST_7_DAYS, local(2026, 5, 13, 14), NOW),
        (Period.LAST_30_DAYS, local(2026, 4, 20, 14), NOW),
        (Period.LAST_365_DAYS, local(2025, 5, 20, 14), NOW),
    ],
)
def test_current_span(period: Period, start: datetime, end: datetime) -> None:
    """Test start and end of every period."""
    assert current_span(period, clock(NOW)) == Span(start, end)


@pytest.mark.parametrize(
    ("period", "start", "end"),
    [
        (Period.TODAY, local(2026, 5, 19), local(2026, 5, 19, 14)),
        (Period.YESTERDAY, local(2026, 5, 18), local(2026, 5, 19)),
        (Period.WEEK_TO_DATE, local(2026, 5, 11), local(2026, 5, 13, 14)),
        (Period.LAST_WEEK, local(2026, 5, 4), local(2026, 5, 11)),
        (Period.MONTH_TO_DATE, local(2026, 4, 1), local(2026, 4, 20, 14)),
        (Period.LAST_MONTH, local(2026, 3, 1), local(2026, 4, 1)),
        (Period.QUARTER_TO_DATE, local(2026, 1, 1), local(2026, 2, 20, 14)),
        (Period.LAST_QUARTER, local(2025, 10, 1), local(2026, 1, 1)),
        (Period.LAST_7_DAYS, local(2026, 5, 6, 14), local(2026, 5, 13, 14)),
    ],
)
def test_previous_period(period: Period, start: datetime, end: datetime) -> None:
    """Test that a running period is compared up to the same position."""
    assert previous_period_span(period, clock(NOW)) == Span(start, end)


@pytest.mark.parametrize(
    ("period", "start", "end"),
    [
        (Period.TODAY, local(2025, 5, 20), local(2025, 5, 20, 14)),
        (Period.YESTERDAY, local(2025, 5, 19), local(2025, 5, 20)),
        # Same weekday, 52 weeks earlier
        (Period.WEEK_TO_DATE, local(2025, 5, 19), local(2025, 5, 21, 14)),
        (Period.LAST_WEEK, local(2025, 5, 12), local(2025, 5, 19)),
        (Period.MONTH_TO_DATE, local(2025, 5, 1), local(2025, 5, 20, 14)),
        (Period.LAST_MONTH, local(2025, 4, 1), local(2025, 5, 1)),
        (Period.QUARTER_TO_DATE, local(2025, 4, 1), local(2025, 5, 20, 14)),
        (Period.YEAR_TO_DATE, local(2025, 1, 1), local(2025, 5, 20, 14)),
        (Period.LAST_YEAR, local(2024, 1, 1), local(2025, 1, 1)),
        (Period.LAST_30_DAYS, local(2025, 4, 20, 14), local(2025, 5, 20, 14)),
    ],
)
def test_previous_year(period: Period, start: datetime, end: datetime) -> None:
    """Test the same dates one year earlier."""
    assert previous_year_span(period, clock(NOW)) == Span(start, end)


def test_month_without_the_same_day() -> None:
    """Test 31 March: February ends earlier, so all of it is the reference."""
    span = previous_period_span(Period.MONTH_TO_DATE, clock(local(2026, 3, 31, 9)))
    assert span == Span(local(2026, 2, 1), local(2026, 3, 1))


def test_leap_day() -> None:
    """Test 29 February, which has no counterpart in the previous year."""
    now = clock(local(2024, 2, 29, 9))
    assert previous_year_span(Period.TODAY, now) is None
    assert reference_spans(Period.TODAY, Basis.PREVIOUS_YEAR, now, 1) == []
    assert previous_year_span(Period.MONTH_TO_DATE, now) == Span(
        local(2023, 2, 1), local(2023, 3, 1)
    )
    assert previous_year_span(Period.YEAR_TO_DATE, now) == Span(
        local(2023, 1, 1), local(2023, 3, 1)
    )


def test_day_after_leap_day() -> None:
    """Test that a single day is compared with a single day."""
    now = clock(local(2025, 3, 1, 9))
    span = previous_year_span(Period.YESTERDAY, now)
    assert span == Span(local(2024, 2, 28), local(2024, 2, 29))
    rolling = previous_year_span(Period.LAST_7_DAYS, now)
    assert rolling is not None
    assert rolling.days == 7


def test_daylight_saving_time() -> None:
    """Test that the wall clock counts, and that the length is the real one."""
    # The clocks were changed on 29 March 2026 in Germany.
    now = clock(local(2026, 3, 30))
    assert current_span(Period.YESTERDAY, now).days == pytest.approx(23 / 24)
    span = previous_period_span(Period.TODAY, clock(local(2026, 3, 30, 14)))
    assert span == Span(local(2026, 3, 29), local(2026, 3, 29, 14))
    assert span.days * 24 == pytest.approx(13)


def test_midnight() -> None:
    """Test the first moment of a year: all running periods are empty."""
    now = clock(local(2026, 1, 1))
    for period in (Period.TODAY, Period.MONTH_TO_DATE, Period.YEAR_TO_DATE):
        assert current_span(period, now).empty
        span = previous_year_span(period, now)
        assert span is not None
        assert span.empty
    # The last hour of the old year is not written yet.
    late = Clock(local(2026, 1, 1), local(2025, 12, 31, 23))
    assert current_span(Period.YEAR_TO_DATE, late).empty


def test_billing_year() -> None:
    """Test a year which does not start in January."""
    billing = BillingStart(10, 15)
    now = clock(NOW, billing)
    assert full_span(Period.BILLING_YEAR_TO_DATE, now) == Span(
        local(2025, 10, 15), local(2026, 10, 15)
    )
    assert current_span(Period.LAST_BILLING_YEAR, now) == Span(
        local(2024, 10, 15), local(2025, 10, 15)
    )
    assert previous_year_span(Period.BILLING_YEAR_TO_DATE, now) == Span(
        local(2024, 10, 15), local(2025, 5, 20, 14)
    )
    # The first day belongs to the new billing year.
    first = clock(local(2026, 10, 15, 3), billing)
    assert current_span(Period.BILLING_YEAR_TO_DATE, first).start == local(2026, 10, 15)


def test_billing_year_on_the_last_day_of_february() -> None:
    """Test a start which does not exist every year."""
    billing = BillingStart(2, 29)
    assert full_span(Period.BILLING_YEAR_TO_DATE, clock(NOW, billing)) == Span(
        local(2026, 2, 28), local(2027, 2, 28)
    )
    assert full_span(
        Period.BILLING_YEAR_TO_DATE, clock(local(2024, 5, 1), billing)
    ) == Span(local(2024, 2, 29), local(2025, 2, 28))


def test_several_years() -> None:
    """Test the spans for the average of several years."""
    spans = reference_spans(Period.LAST_MONTH, Basis.YEARS_AVERAGE, clock(NOW), 3)
    assert [span.start.year for span in spans] == [2025, 2024, 2023]
    assert shift_years(spans[0].start, -2) == spans[2].start


def test_yearly_previous_period_is_the_previous_year() -> None:
    """Test that both comparisons of a year are the same."""
    now = clock(NOW)
    assert reference_spans(
        Period.YEAR_TO_DATE, Basis.PREVIOUS_PERIOD, now, 1
    ) == reference_spans(Period.YEAR_TO_DATE, Basis.PREVIOUS_YEAR, now, 1)
