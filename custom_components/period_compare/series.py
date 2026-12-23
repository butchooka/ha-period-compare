"""Compact storage for the hourly statistics of one source."""

from array import array
from bisect import bisect_left
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from itertools import pairwise

from .const import Kind
from .spans import Span

HOUR = 3600.0


@dataclass(frozen=True, slots=True)
class HourRow:
    """Statistics of one hour.

    The value is the change of a counter or the mean of a measurement.
    """

    start: float
    value: float
    minimum: float | None = None
    maximum: float | None = None


@dataclass(slots=True)
class Bucket:
    """All hours of one day or month."""

    total: float = 0.0
    hours: int = 0

    def value(self, kind: Kind) -> float:
        """Return the sum of a counter or the mean of a measurement."""
        return self.total if kind is Kind.SUM else self.total / self.hours


class HourlySeries:
    """Hourly values in chronological order.

    Three years are about 26,000 hours. Arrays need 32 bytes per hour, and prefix
    sums make the total of any period two lookups instead of a loop.
    """

    def __init__(self, kind: Kind, zone: tzinfo) -> None:
        """Initialize an empty series."""
        self.kind = kind
        self._zone = zone
        self._starts = array("d")
        self._minimums = array("d")
        self._maximums = array("d")
        # _prefix[i] is the total of the first i hours.
        self._prefix = array("d", [0.0])
        self._days: dict[date, Bucket] = {}
        self._day_end = float("-inf")
        self._day = date.min
        # Start and change of the hours which do not count
        self.ignored: dict[float, float] = {}

    def __len__(self) -> int:
        """Return the number of hours."""
        return len(self._starts)

    @property
    def first(self) -> float | None:
        """Return the start of the first hour."""
        return self._starts[0] if self._starts else None

    @property
    def end(self) -> float | None:
        """Return the end of the last hour."""
        return self._starts[-1] + HOUR if self._starts else None

    def extend(self, rows: Iterable[HourRow]) -> None:
        """Append hours, rows which are not newer than the last one are skipped."""
        last = self._starts[-1] if self._starts else float("-inf")
        for row in rows:
            if row.start <= last:
                continue
            last = row.start
            self._starts.append(row.start)
            self._prefix.append(self._prefix[-1] + row.value)
            if self.kind is Kind.MEAN:
                self._minimums.append(row.value if row.minimum is None else row.minimum)
                self._maximums.append(row.value if row.maximum is None else row.maximum)
            bucket = self._days.setdefault(self._local_day(row.start), Bucket())
            bucket.total += row.value
            bucket.hours += 1

    def ignore(self, changes: Mapping[float, float]) -> None:
        """Leave out the changes of a counter in some hours."""
        self._subtract(changes)
        self.ignored.update(changes)

    def restore(self) -> None:
        """Count all hours again."""
        self._subtract({start: -change for start, change in self.ignored.items()})
        self.ignored.clear()

    def _subtract(self, changes: Mapping[float, float]) -> None:
        """Change the values of some hours."""
        if not changes:
            return
        removed = 0.0
        for index, start in enumerate(self._starts, 1):
            if (change := changes.get(start)) is not None:
                removed += change
                day = datetime.fromtimestamp(start, self._zone).date()
                self._days[day].total -= change
            self._prefix[index] -= removed

    def _local_day(self, start: float) -> date:
        """Return the local day of an hour, looked up only once per day."""
        if start >= self._day_end:
            moment = datetime.fromtimestamp(start, self._zone)
            self._day = moment.date()
            midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0, fold=0)
            self._day_end = (midnight + timedelta(days=1)).timestamp()
        return self._day

    def _slice(self, span: Span) -> tuple[int, int]:
        """Return the index range of the hours which start within the span."""
        return (
            bisect_left(self._starts, span.start.timestamp()),
            bisect_left(self._starts, span.end.timestamp()),
        )

    def covers(self, moment: datetime, tolerance: float = 0.0) -> bool:
        """Return True if the data starts early enough for the moment."""
        return self.first is not None and self.first <= moment.timestamp() + tolerance

    def total(self, span: Span) -> float | None:
        """Return the sum of all changes, None before the first data.

        Without rows inside the span the counter did not report anything, for
        example a solar inverter at night. That is a sum of zero.
        """
        if self.first is None or self.first >= span.end.timestamp():
            return 0.0 if self.first is not None and span.empty else None
        low, high = self._slice(span)
        return self._prefix[high] - self._prefix[low]

    def mean(self, span: Span) -> float | None:
        """Return the mean of all hours."""
        low, high = self._slice(span)
        if low >= high:
            return None
        return (self._prefix[high] - self._prefix[low]) / (high - low)

    def minimum(self, span: Span) -> float | None:
        """Return the lowest value of a measurement."""
        low, high = self._slice(span)
        return min(self._minimums[low:high], default=None)

    def maximum(self, span: Span) -> float | None:
        """Return the highest value of a measurement."""
        low, high = self._slice(span)
        return max(self._maximums[low:high], default=None)

    def value(self, span: Span) -> float | None:
        """Return the sum of a counter or the mean of a measurement."""
        return self.total(span) if self.kind is Kind.SUM else self.mean(span)

    def everything(self) -> Iterator[tuple[float, float]]:
        """Yield start and value of each hour."""
        for start, (before, after) in zip(
            self._starts, pairwise(self._prefix), strict=True
        ):
            yield start, after - before

    def days(self, first: date, last: date) -> dict[date, float]:
        """Return the value of each day with data, both limits included."""
        return {
            day: bucket.value(self.kind)
            for day, bucket in self._days.items()
            if first <= day <= last
        }

    def months(self, first: date, last: date) -> dict[date, float]:
        """Return the value of each month with data, keyed by its first day."""
        buckets: dict[date, Bucket] = {}
        for day, bucket in self._days.items():
            if first <= day <= last:
                month = buckets.setdefault(day.replace(day=1), Bucket())
                month.total += bucket.total
                month.hours += bucket.hours
        return {month: bucket.value(self.kind) for month, bucket in buckets.items()}
