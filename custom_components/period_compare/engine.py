"""Calculate all sensors from the hourly series. No Home Assistant code here."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from .const import (
    MAX_AVERAGE_YEARS,
    MIN_AVERAGE_YEARS,
    MIN_FACTOR_DAYS,
    Basis,
    Kind,
    Period,
    PriceMode,
)
from .forecast import Forecast, make_forecast, shift_same_weekday
from .plan import FORECAST_NAMES, Metric, SensorPlan, Settings
from .series import HOUR, HourlySeries, HourRow
from .spans import (
    SPECS,
    Clock,
    Span,
    Unit,
    current_span,
    floor_hour,
    full_span,
    reference_spans,
    shift_months,
    shift_years,
    start_of_day,
)

DAY = 86400.0


@dataclass(slots=True)
class Reading:
    """State and attributes of one sensor."""

    value: float | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class PriceSeries:
    """Hourly prices with a fallback for hours without a recorded price."""

    current: float | None
    hourly: dict[float, float] = field(default_factory=dict)


def cutoff_for(series: HourlySeries, now: datetime) -> datetime:
    """Return the end of the last complete hour.

    The recorder needs a few seconds to write the last hour. Until then, stop one
    hour earlier, so the reference does not contain more time than the period.
    """
    cutoff = floor_hour(now)
    end = series.end
    if end is not None and cutoff.timestamp() - end == HOUR:
        return datetime.fromtimestamp(end, now.tzinfo)
    return cutoff


def earliest_needed(settings: Settings, now: datetime) -> datetime | None:
    """Return the first moment the calculation needs, None for everything."""
    metrics = {plan.metric for plan in settings.sensors()}
    if Basis.YEARS_AVERAGE in settings.comparisons or metrics & {
        Metric.RECORD_DAY,
        Metric.RECORD_MONTH,
    }:
        return None
    clock = Clock(now, floor_hour(now), settings.billing)
    moments = [now]
    for period in settings.periods:
        moments.append(current_span(period, clock).start)
        for basis in settings.comparisons:
            spans = reference_spans(period, basis, clock, 1)
            moments.extend(span.start for span in spans)
        if settings.forecast and period in FORECAST_NAMES:
            days = 370 if settings.changes else MIN_FACTOR_DAYS + 1
            start = min(full_span(period, clock).start, now - timedelta(days=days))
            moments.append(shift_years(start, -1))
    # One more day, so the first hour has a predecessor to calculate the change.
    return start_of_day(min(moments)) - timedelta(days=1)


class Calculator:
    """Calculate the sensors for one moment."""

    def __init__(
        self,
        settings: Settings,
        series: HourlySeries,
        now: datetime,
        price: PriceSeries | None = None,
    ) -> None:
        """Initialize."""
        self._settings = settings
        self._series = series
        self._now = now
        self._clock = Clock(now, cutoff_for(series, now), settings.billing)
        self._costs = self._cost_series(price) if settings.has_cost else None
        self._price = price
        self._forecasts: dict[Period, Forecast] = {}

    def run(self) -> dict[str, Reading]:
        """Return the readings of all sensors."""
        return {plan.key: self._reading(plan) for plan in self._settings.sensors()}

    def _reading(self, plan: SensorPlan) -> Reading:
        """Return the reading of one sensor."""
        if plan.period is None:
            return self._record(plan.metric)
        period = plan.period
        if plan.metric in (Metric.FORECAST, Metric.FORECAST_COST):
            return self._forecast(period, cost=plan.metric is Metric.FORECAST_COST)
        span = current_span(period, self._clock)
        if plan.basis is not None:
            return self._comparison(plan, period, span)
        if plan.metric is Metric.COST:
            return self._cost(span)
        if plan.metric is Metric.TARGET_PERCENT:
            return self._target(period, span)
        if plan.metric in (
            Metric.HIGHEST_DAY,
            Metric.LOWEST_DAY,
            Metric.HIGHEST_MONTH,
            Metric.LOWEST_MONTH,
        ):
            return self._extreme(plan.metric, span)

        reading = Reading(attributes=self._span_attributes(span))
        if plan.metric is Metric.VALUE:
            reading.value = self._series.value(span)
        elif plan.metric is Metric.MINIMUM:
            reading.value = self._series.minimum(span)
        elif plan.metric is Metric.MAXIMUM:
            reading.value = self._series.maximum(span)
        elif plan.metric is Metric.DAILY_AVERAGE:
            total = self._series.total(span)
            if total is not None and self._complete(span) and span.days:
                reading.value = total / span.days
        return reading

    def _span_attributes(self, span: Span) -> dict[str, Any]:
        """Describe the period, and warn when it started before the first data."""
        attributes: dict[str, Any] = {"period_start": span.start.isoformat()}
        if not self._complete(span):
            attributes["data_complete"] = False
            if (first := self._data_start()) is not None:
                attributes["data_since"] = first.isoformat()
        return attributes

    def _complete(self, span: Span) -> bool:
        """Return True if the source already existed at the start of the span.

        A source which was set up during the first day still counts as complete for
        longer periods: at most five percent of the period, and at most one day.
        """
        tolerance = min(DAY, span.days * DAY * 0.05)
        return self._series.covers(span.start, tolerance)

    def _comparison(self, plan: SensorPlan, period: Period, span: Span) -> Reading:
        """Compare a period with one or more earlier spans."""
        assert plan.basis is not None
        spans = reference_spans(period, plan.basis, self._clock, MAX_AVERAGE_YEARS)
        spans = [span for span in spans if self._complete(span)]
        reading = Reading()
        if plan.basis is Basis.YEARS_AVERAGE:
            reading.attributes["years"] = [span.start.year for span in spans]
            if len(spans) < MIN_AVERAGE_YEARS:
                return reading
        elif spans:
            reading.attributes["reference_start"] = spans[0].start.isoformat()
            reading.attributes["reference_end"] = spans[0].end.isoformat()
        else:
            reading.attributes["data_complete"] = False
            return reading

        values = [
            value for span in spans if (value := self._series.value(span)) is not None
        ]
        if not values:
            return reading
        reference = sum(values) / len(values)
        if plan.metric is Metric.REFERENCE:
            reading.value = reference
            return reading

        # Comparing a period with missing days would show a decline which is none.
        current = self._series.value(span) if self._complete(span) else None
        if current is None:
            return reading
        if plan.metric is Metric.CHANGE:
            reading.value = current - reference
        elif reference:
            reading.value = (current - reference) / abs(reference) * 100
        return reading

    def _extreme(self, metric: Metric, span: Span) -> Reading:
        """Return the highest or lowest day or month within the span."""
        # The running day and month are not finished, so they are no candidates.
        if metric in (Metric.HIGHEST_DAY, Metric.LOWEST_DAY):
            candidates = self._complete_days(span)
        else:
            candidates = self._complete_months(span)
        highest = metric in (Metric.HIGHEST_DAY, Metric.HIGHEST_MONTH)
        return self._pick(candidates, highest=highest)

    def _data_start(self) -> datetime | None:
        """Return the first moment with data."""
        if self._series.first is None:
            return None
        return datetime.fromtimestamp(self._series.first, self._now.tzinfo)

    def _complete_days(self, span: Span | None = None) -> dict[date, float]:
        """Return the values of all finished days within the span."""
        if (first := self._data_start()) is None:
            return {}
        last = start_of_day(self._clock.cutoff)
        if span is not None:
            first = max(first, span.start)
            last = min(last, start_of_day(span.end))
        if first != start_of_day(first):
            first = start_of_day(first) + timedelta(days=1)
        return self._series.days(first.date(), (last - timedelta(days=1)).date())

    def _complete_months(self, span: Span | None = None) -> dict[date, float]:
        """Return the values of all finished calendar months within the span."""
        if (first := self._data_start()) is None:
            return {}
        last = self._clock.cutoff
        if span is not None:
            first = max(first, span.start)
            last = min(last, span.end)
        # A source which was set up during the first day still has a full month.
        if first.day != 1:
            first = shift_months(start_of_day(first).replace(day=1), 1)
        last = start_of_day(last).replace(day=1)
        return self._series.months(first.date(), (last - timedelta(days=1)).date())

    @staticmethod
    def _pick(candidates: dict[date, float], *, highest: bool) -> Reading:
        """Return the best candidate together with its date."""
        if not candidates:
            return Reading()
        choose = max if highest else min
        day = choose(candidates, key=lambda item: candidates[item])
        return Reading(candidates[day], {"date": day.isoformat()})

    def _record(self, metric: Metric) -> Reading:
        """Return the highest day or month since the first data."""
        if metric is Metric.RECORD_DAY:
            return self._pick(self._complete_days(), highest=True)
        return self._pick(self._complete_months(), highest=True)

    def _forecast(self, period: Period, *, cost: bool) -> Reading:
        """Return the expected total at the end of the period."""
        if period not in self._forecasts:
            weekly = SPECS[period].unit is Unit.WEEK
            self._forecasts[period] = make_forecast(
                self._series,
                full_span(period, self._clock),
                self._clock.cutoff,
                self._settings.changes,
                shift_same_weekday if weekly else shift_years,
            )
        forecast = self._forecasts[period]
        if cost:
            return self._forecast_cost(period, forecast)
        attributes: dict[str, Any] = {
            "so_far": _rounded(forecast.so_far),
            "previous_year_rest": _rounded(forecast.reference_rest),
            "factor": _rounded(forecast.factor),
            "factor_days": forecast.factor_days,
        }
        if forecast.change_date:
            attributes["change_date"] = forecast.change_date.isoformat()
        if forecast.reason:
            attributes["reason"] = forecast.reason
        return Reading(forecast.value, attributes)

    def _target(self, period: Period, span: Span) -> Reading:
        """Return how much of the target is reached."""
        target = self._settings.targets[period]
        value = self._series.value(span)
        if value is None:
            return Reading(attributes={"target": target})
        return Reading(
            value / target * 100,
            {"target": target, "remaining": _rounded(max(0.0, target - value))},
        )

    def _cost_series(self, price: PriceSeries | None) -> HourlySeries | None:
        """Multiply each hour with its price."""
        if self._settings.price_mode is PriceMode.FIXED:
            return None
        if price is None or (price.current is None and not price.hourly):
            return None
        costs = HourlySeries(Kind.SUM, self._now.tzinfo)  # type: ignore[arg-type]
        costs.extend(self._cost_rows(price))
        return costs

    def _cost_rows(self, price: PriceSeries) -> Iterable[HourRow]:
        """Yield the cost of each hour.

        Hours without a recorded price use the last known one. Hours before the
        first recorded price use the first one.
        """
        known = next(iter(price.hourly.values()), price.current)
        assert known is not None
        for start, change in self._series.everything():
            known = price.hourly.get(start, known)
            yield HourRow(start, change * known)

    def _cost(self, span: Span) -> Reading:
        """Return the cost of the span."""
        reading = Reading(attributes=self._span_attributes(span))
        if self._settings.price_mode is PriceMode.FIXED:
            total = self._series.total(span)
            if total is not None:
                reading.value = total * self._settings.price_fixed
            return reading
        if self._costs is not None:
            reading.value = self._costs.total(span)
            assert self._price is not None
            reading.attributes["price_history"] = bool(self._price.hourly)
        return reading

    def _forecast_cost(self, period: Period, forecast: Forecast) -> Reading:
        """Return the cost so far plus the rest at the current price."""
        if self._settings.price_mode is PriceMode.FIXED:
            current: float | None = self._settings.price_fixed
        else:
            current = self._price.current if self._price else None
        if forecast.value is None or forecast.so_far is None or current is None:
            return Reading()
        span = current_span(period, self._clock)
        so_far = self._cost(span).value
        if so_far is None:
            return Reading()
        rest = (forecast.value - forecast.so_far) * current
        return Reading(so_far + rest, {"so_far": _rounded(so_far)})


def _rounded(value: float | None) -> float | None:
    """Return a value which is easy to read in the attributes."""
    return None if value is None else round(value, 4)
