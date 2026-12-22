"""Build artificial hourly statistics."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from custom_components.period_compare.const import Kind
from custom_components.period_compare.series import HourlySeries, HourRow

BERLIN = ZoneInfo("Europe/Berlin")


def local(year: int, month: int = 1, day: int = 1, hour: int = 0) -> datetime:
    """Return a moment in the test time zone."""
    return datetime(year, month, day, hour, tzinfo=BERLIN)


def hours(start: datetime, end: datetime) -> list[datetime]:
    """Return the start of every real hour, in local time."""
    current = start.astimezone(UTC)
    result = []
    while current < end.astimezone(UTC):
        result.append(current.astimezone(start.tzinfo))
        current += timedelta(hours=1)
    return result


def build(
    start: datetime,
    end: datetime,
    value: float | Callable[[datetime], float | None] = 1.0,
    kind: Kind = Kind.SUM,
) -> HourlySeries:
    """Return a series, a value of None leaves out the hour."""
    series = HourlySeries(kind, BERLIN)
    rows = []
    for moment in hours(start, end):
        number = value(moment) if callable(value) else value
        if number is not None:
            rows.append(HourRow(moment.timestamp(), number, number - 1, number + 1))
    series.extend(rows)
    return series
