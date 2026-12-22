"""Calendar arithmetic: which hours belong to a period and to its references.

All moments are aware datetimes in the time zone of the user. Shifting a moment
keeps the wall clock time, so a comparison "until the same day" also stops at the
same time of day when daylight saving time changed in between.
"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum, auto

from .const import Basis, Period


class Unit(Enum):
    """Calendar unit a period is made of."""

    DAY = auto()
    WEEK = auto()
    MONTH = auto()
    QUARTER = auto()
    YEAR = auto()
    BILLING_YEAR = auto()
    ROLLING = auto()


@dataclass(frozen=True, slots=True)
class PeriodSpec:
    """Describe a period."""

    unit: Unit
    running: bool
    days: int = 0


SPECS: dict[Period, PeriodSpec] = {
    Period.TODAY: PeriodSpec(Unit.DAY, running=True),
    Period.YESTERDAY: PeriodSpec(Unit.DAY, running=False),
    Period.WEEK_TO_DATE: PeriodSpec(Unit.WEEK, running=True),
    Period.LAST_WEEK: PeriodSpec(Unit.WEEK, running=False),
    Period.MONTH_TO_DATE: PeriodSpec(Unit.MONTH, running=True),
    Period.LAST_MONTH: PeriodSpec(Unit.MONTH, running=False),
    Period.QUARTER_TO_DATE: PeriodSpec(Unit.QUARTER, running=True),
    Period.LAST_QUARTER: PeriodSpec(Unit.QUARTER, running=False),
    Period.YEAR_TO_DATE: PeriodSpec(Unit.YEAR, running=True),
    Period.LAST_YEAR: PeriodSpec(Unit.YEAR, running=False),
    Period.BILLING_YEAR_TO_DATE: PeriodSpec(Unit.BILLING_YEAR, running=True),
    Period.LAST_BILLING_YEAR: PeriodSpec(Unit.BILLING_YEAR, running=False),
    Period.LAST_7_DAYS: PeriodSpec(Unit.ROLLING, running=True, days=7),
    Period.LAST_30_DAYS: PeriodSpec(Unit.ROLLING, running=True, days=30),
    Period.LAST_365_DAYS: PeriodSpec(Unit.ROLLING, running=True, days=365),
}

# For these the previous period is the previous year, one comparison is enough.
YEARLY_PERIODS = frozenset(
    {
        Period.YEAR_TO_DATE,
        Period.LAST_YEAR,
        Period.BILLING_YEAR_TO_DATE,
        Period.LAST_BILLING_YEAR,
        Period.LAST_365_DAYS,
    }
)

_MONTHS = {Unit.MONTH: 1, Unit.QUARTER: 3, Unit.YEAR: 12, Unit.BILLING_YEAR: 12}


@dataclass(frozen=True, slots=True)
class Span:
    """Half-open range of time."""

    start: datetime
    end: datetime

    @property
    def days(self) -> float:
        """Return the real length in days, a day of 23 hours is shorter."""
        return max(0.0, self.end.timestamp() - self.start.timestamp()) / 86400

    @property
    def empty(self) -> bool:
        """Return True if the range contains no time."""
        return self.end.timestamp() <= self.start.timestamp()


@dataclass(frozen=True, slots=True)
class BillingStart:
    """First day of the billing year."""

    month: int = 1
    day: int = 1


@dataclass(frozen=True, slots=True)
class Clock:
    """The moment of the calculation.

    The cutoff is the end of the last complete hour, running periods end there.
    """

    now: datetime
    cutoff: datetime
    billing: BillingStart = BillingStart()


def floor_hour(moment: datetime) -> datetime:
    """Return the start of the hour."""
    return moment.replace(minute=0, second=0, microsecond=0)


def start_of_day(moment: datetime) -> datetime:
    """Return midnight of the day."""
    return moment.replace(hour=0, minute=0, second=0, microsecond=0, fold=0)


def shift_months(moment: datetime, months: int) -> datetime:
    """Move by whole months and keep day and time.

    When the target month has no such day, for example 29 February in a normal
    year, the result is the end of that month.
    """
    year, month = divmod(moment.year * 12 + moment.month - 1 + months, 12)
    month += 1
    if moment.day > monthrange(year, month)[1]:
        first = start_of_day(moment).replace(year=year, month=month, day=1)
        return shift_months(first, 1)
    return moment.replace(year=year, month=month)


def shift_years(moment: datetime, years: int) -> datetime:
    """Move by whole years, see shift_months."""
    return shift_months(moment, 12 * years)


def _unit_start(moment: datetime, unit: Unit, billing: BillingStart) -> datetime:
    """Return the start of the unit which contains the moment."""
    day = start_of_day(moment)
    if unit is Unit.DAY:
        return day
    if unit is Unit.WEEK:
        return day - timedelta(days=day.weekday())
    if unit is Unit.MONTH:
        return day.replace(day=1)
    if unit is Unit.QUARTER:
        return day.replace(month=(day.month - 1) // 3 * 3 + 1, day=1)
    if unit is Unit.YEAR:
        return day.replace(month=1, day=1)
    if unit is Unit.BILLING_YEAR:
        start = _billing_start(day, day.year, billing)
        return start if start <= day else _billing_start(day, day.year - 1, billing)
    raise ValueError(f"{unit} has no start")


def _billing_start(day: datetime, year: int, billing: BillingStart) -> datetime:
    """Return the start of the billing year which begins in the calendar year."""
    last_day = monthrange(year, billing.month)[1]
    return day.replace(year=year, month=billing.month, day=min(billing.day, last_day))


def _move_unit(
    moment: datetime, unit: Unit, count: int, billing: BillingStart
) -> datetime:
    """Move the start of a unit to the start of another one."""
    if unit is Unit.DAY:
        return moment + timedelta(days=count)
    if unit is Unit.WEEK:
        return moment + timedelta(days=7 * count)
    if unit is Unit.BILLING_YEAR:
        return _billing_start(moment, moment.year + count, billing)
    return shift_months(moment, _MONTHS[unit] * count)


def full_span(period: Period, clock: Clock) -> Span:
    """Return the complete period, including the part in the future."""
    spec = SPECS[period]
    if spec.unit is Unit.ROLLING:
        return Span(clock.cutoff - timedelta(days=spec.days), clock.cutoff)
    start = _unit_start(clock.now, spec.unit, clock.billing)
    if spec.running:
        return Span(start, _move_unit(start, spec.unit, 1, clock.billing))
    return Span(_move_unit(start, spec.unit, -1, clock.billing), start)


def current_span(period: Period, clock: Clock) -> Span:
    """Return the period, a running one ends with the last complete hour."""
    spec = SPECS[period]
    span = full_span(period, clock)
    if spec.unit is Unit.ROLLING or not spec.running:
        return span
    return Span(span.start, max(span.start, min(clock.cutoff, span.end)))


def _shift_back(moment: datetime, unit: Unit) -> datetime:
    """Move any moment back by one unit, to the same position."""
    if unit is Unit.DAY:
        return moment - timedelta(days=1)
    if unit is Unit.WEEK:
        return moment - timedelta(days=7)
    return shift_months(moment, -_MONTHS[unit])


def previous_period_span(period: Period, clock: Clock) -> Span:
    """Return the span right before the period, up to the same position."""
    spec = SPECS[period]
    current = current_span(period, clock)
    if spec.unit is Unit.ROLLING:
        return Span(current.start - timedelta(days=spec.days), current.start)
    start = _move_unit(current.start, spec.unit, -1, clock.billing)
    if not spec.running:
        return Span(start, current.start)
    end = _shift_back(current.end, spec.unit)
    return Span(start, max(start, min(end, current.start)))


def previous_year_span(period: Period, clock: Clock, years: int = 1) -> Span | None:
    """Return the same span some years earlier.

    Weeks move by 52 weeks, so the weekdays stay the same. A single day which does
    not exist in the other year, 29 February, has no counterpart.
    """
    spec = SPECS[period]
    current = current_span(period, clock)
    if spec.unit is Unit.WEEK:
        offset = timedelta(days=364 * years)
        return Span(current.start - offset, current.end - offset)
    if spec.unit is Unit.DAY:
        start = shift_years(current.start, -years)
        if start.day != current.start.day:
            return None
        length = current.end.replace(tzinfo=None) - current.start.replace(tzinfo=None)
        return Span(start, start + length)
    if spec.unit is Unit.ROLLING:
        end = shift_years(current.end, -years)
        return Span(end - timedelta(days=spec.days), end)
    if spec.unit is Unit.BILLING_YEAR:
        start = _move_unit(current.start, spec.unit, -years, clock.billing)
    else:
        start = shift_years(current.start, -years)
    limit = _move_unit(start, spec.unit, 1, clock.billing)
    if not spec.running:
        return Span(start, limit)
    return Span(start, max(start, min(shift_years(current.end, -years), limit)))


def reference_spans(
    period: Period, basis: Basis, clock: Clock, max_years: int
) -> list[Span]:
    """Return the spans a comparison is based on."""
    if basis is Basis.PREVIOUS_PERIOD and period not in YEARLY_PERIODS:
        return [previous_period_span(period, clock)]
    count = max_years if basis is Basis.YEARS_AVERAGE else 1
    spans = (previous_year_span(period, clock, years) for years in range(1, count + 1))
    return [span for span in spans if span is not None]
