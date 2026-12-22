"""Forecast of a running period from the same dates of the previous year.

Basis is: so far + rest of last year x (so far / last year until the same day).

That ratio is wrong as soon as the installation changed, for example after adding
solar panels. Then last year contains days with the old and the new installation,
and both need their own factor. So the time line is cut at every change, and each
part of the previous year gets the factor which belongs to its installation.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from itertools import pairwise

from .const import MIN_CHANGE_DAYS, MIN_FACTOR_DAYS
from .series import HourlySeries
from .spans import Span, shift_years

type YearShift = Callable[[datetime, int], datetime]


def shift_same_weekday(moment: datetime, years: int) -> datetime:
    """Move by 52 weeks per year, for periods where the weekday matters."""
    return moment + timedelta(days=364 * years)


@dataclass(slots=True)
class Forecast:
    """Result with everything needed to check it by hand."""

    value: float | None = None
    so_far: float | None = None
    reference_rest: float | None = None
    factor: float | None = None
    factor_days: int = 0
    change_date: date | None = None
    reason: str | None = None


@dataclass(slots=True)
class _Ratio:
    """Sums of days whose counterpart had one certain installation."""

    actual: float = 0.0
    reference: float = 0.0
    days: float = 0.0

    @property
    def factor(self) -> float | None:
        """Return how much more the current year delivers."""
        return self.actual / self.reference if self.reference > 0 else None


@dataclass(slots=True)
class _Ratios:
    """Ratios between two states of the installation."""

    pairs: dict[tuple[int, int], _Ratio] = field(
        default_factory=lambda: defaultdict(_Ratio)
    )

    def factor(self, old: int, new: int) -> float | None:
        """Return the factor between two states, over a third one if needed."""
        if (direct := self._edge(old, new)) is not None:
            return direct
        for middle in {state for pair in self.pairs for state in pair}:
            first = self._edge(middle, old)
            second = self._edge(middle, new)
            if first and second is not None:
                return second / first
        return None

    def _edge(self, old: int, new: int) -> float | None:
        """Return a directly measured factor, if it is based on enough days."""
        ratio = self.pairs.get((old, new))
        if ratio is None or ratio.days < MIN_CHANGE_DAYS:
            return None
        return ratio.factor


def make_forecast(
    series: HourlySeries,
    full: Span,
    cutoff: datetime,
    changes: Sequence[date] = (),
    shift: YearShift = shift_years,
) -> Forecast:
    """Return the expected total of a period which has not ended yet."""
    cutoff = max(full.start, min(cutoff, full.end))
    result = Forecast(so_far=series.total(Span(full.start, cutoff)))
    if result.so_far is None or not series.covers(full.start, 86400):
        result.reason = "period_incomplete"
        return result
    if cutoff >= full.end:
        result.value = result.so_far
        return result

    bounds = [
        cutoff.replace(
            year=change.year, month=change.month, day=change.day, hour=0, fold=0
        )
        for change in changes
    ]
    bounds = sorted(bound for bound in bounds if bound <= cutoff)
    if bounds and shift(bounds[-1], 1) > full.start:
        result.change_date = bounds[-1].date()

    rest = Span(cutoff, full.end)
    if not series.covers(shift(rest.start, -1)):
        result.reason = "no_previous_year"
        return result

    now_state = len(bounds)
    ratios = _collect_ratios(series, full, cutoff, bounds, shift)
    value = result.so_far
    reference_rest = 0.0
    for part in _cut(rest, [shift(bound, 1) for bound in bounds]):
        year_before = _year_before(part, shift)
        reference = series.total(year_before)
        if reference is None:
            result.reason = "no_previous_year"
            return result
        state = _state(year_before.start, bounds)
        factor = _factor(ratios, state, now_state)
        if factor is None:
            result.reason = "change_too_recent" if bounds else "no_previous_year"
            return result
        value += reference * factor
        reference_rest += reference

    result.value = value
    result.reference_rest = reference_rest
    if reference_rest > 0:
        result.factor = (value - result.so_far) / reference_rest
    result.factor_days = round(
        sum(ratio.days for (_, new), ratio in ratios.pairs.items() if new == now_state)
    )
    return result


def _factor(ratios: _Ratios, state: int, now_state: int) -> float | None:
    """Return the factor for a part of the previous year."""
    if state != now_state:
        return ratios.factor(state, now_state)
    # Same installation as today, so the factor only describes the weather or the
    # habits of this year. With little data it is pulled towards 1.
    ratio = ratios.pairs.get((state, state))
    if ratio is None or ratio.factor is None:
        return 1.0 if now_state else None
    weight = min(1.0, ratio.days / MIN_FACTOR_DAYS) if now_state else 1.0
    return 1.0 + (ratio.factor - 1.0) * weight


def _collect_ratios(
    series: HourlySeries,
    full: Span,
    cutoff: datetime,
    bounds: list[datetime],
    shift: YearShift,
) -> _Ratios:
    """Compare the days until now with the same days one year earlier."""
    ratios = _Ratios()
    # Without a change this is the running period, but at least two weeks.
    recent = min(full.start, cutoff - timedelta(days=MIN_FACTOR_DAYS))
    oldest = cutoff - timedelta(days=365)
    shifted = [shift(bound, 1) for bound in bounds]
    window = Span(min([recent, *(max(bound, oldest) for bound in bounds)]), cutoff)
    for part in _cut(window, [*bounds, *shifted, recent]):
        year_before = _year_before(part, shift)
        old = _state(year_before.start, bounds)
        new = _state(part.start, bounds)
        if old == new and part.start < recent:
            continue
        if not series.covers(year_before.start):
            # Skip the days before the first data, but use the rest of the part.
            assert series.first is not None
            first = datetime.fromtimestamp(series.first, cutoff.tzinfo)
            begin = shift(first, 1)
            if begin >= part.end:
                continue
            part = Span(begin, part.end)
            year_before = _year_before(part, shift)
        actual = series.total(part)
        reference = series.total(year_before)
        if actual is None or reference is None:
            continue
        ratio = ratios.pairs[old, new]
        ratio.actual += actual
        ratio.reference += reference
        ratio.days += part.days
    return ratios


def _year_before(span: Span, shift: YearShift) -> Span:
    """Return the same dates one year earlier."""
    return Span(shift(span.start, -1), shift(span.end, -1))


def _state(moment: datetime, bounds: Sequence[datetime]) -> int:
    """Return how many changes had happened at a moment."""
    return sum(bound <= moment for bound in bounds)


def _cut(span: Span, bounds: Iterable[datetime]) -> list[Span]:
    """Split a span at all bounds inside of it."""
    inner = sorted({bound for bound in bounds if span.start < bound < span.end})
    edges = [span.start, *inner, span.end]
    return [Span(start, end) for start, end in pairwise(edges)]
