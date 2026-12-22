"""Which sensors the options ask for."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Any

from .const import (
    CONF_BILLING_DAY,
    CONF_BILLING_MONTH,
    CONF_BILLING_YEAR,
    CONF_CHANGE_DATE,
    CONF_CHANGES,
    CONF_COMPARISONS,
    CONF_EXTRAS,
    CONF_FORECAST,
    CONF_OUTPUTS,
    CONF_PERIODS,
    CONF_PRICE,
    CONF_PRICE_ENTITY,
    CONF_PRICE_FIXED,
    CONF_PRICE_MODE,
    CONF_TARGETS,
    Basis,
    Extra,
    Kind,
    Output,
    Period,
    PriceMode,
)
from .spans import SPECS, YEARLY_PERIODS, BillingStart, Unit


class Metric(StrEnum):
    """What a sensor shows."""

    VALUE = "value"
    MINIMUM = "minimum"
    MAXIMUM = "maximum"
    REFERENCE = "reference"
    CHANGE = "change"
    CHANGE_PERCENT = "change_percent"
    DAILY_AVERAGE = "daily_average"
    HIGHEST_DAY = "highest_day"
    LOWEST_DAY = "lowest_day"
    HIGHEST_MONTH = "highest_month"
    LOWEST_MONTH = "lowest_month"
    RECORD_DAY = "record_day"
    RECORD_MONTH = "record_month"
    FORECAST = "forecast"
    COST = "cost"
    FORECAST_COST = "forecast_cost"
    TARGET_PERCENT = "target_percent"


@dataclass(frozen=True, slots=True)
class SensorPlan:
    """One sensor. The key is part of the entity ID and of the unique ID."""

    key: str
    metric: Metric
    period: Period | None = None
    basis: Basis | None = None


# Periods which end in the future, with the name of their forecast.
FORECAST_NAMES: dict[Period, str] = {
    Period.WEEK_TO_DATE: "week",
    Period.MONTH_TO_DATE: "month",
    Period.QUARTER_TO_DATE: "quarter",
    Period.YEAR_TO_DATE: "year",
    Period.BILLING_YEAR_TO_DATE: "billing_year",
}

BILLING_PERIODS = frozenset({Period.BILLING_YEAR_TO_DATE, Period.LAST_BILLING_YEAR})

_OUTPUT_METRICS = {
    Output.REFERENCE: (Metric.REFERENCE, ""),
    Output.CHANGE: (Metric.CHANGE, "_change"),
    Output.CHANGE_PERCENT: (Metric.CHANGE_PERCENT, "_change_percent"),
}
_DAY_EXTRAS = {
    Extra.DAILY_AVERAGE: Metric.DAILY_AVERAGE,
    Extra.HIGHEST_DAY: Metric.HIGHEST_DAY,
    Extra.LOWEST_DAY: Metric.LOWEST_DAY,
}
_MONTH_EXTRAS = {
    Extra.HIGHEST_MONTH: Metric.HIGHEST_MONTH,
    Extra.LOWEST_MONTH: Metric.LOWEST_MONTH,
}
_RECORDS = {
    Extra.RECORD_DAY: Metric.RECORD_DAY,
    Extra.RECORD_MONTH: Metric.RECORD_MONTH,
}


@dataclass(frozen=True, slots=True)
class Settings:
    """Options of a config entry in a typed form."""

    kind: Kind
    percent: bool
    periods: tuple[Period, ...]
    comparisons: tuple[Basis, ...]
    outputs: tuple[Output, ...]
    extras: tuple[Extra, ...]
    forecast: bool
    changes: tuple[date, ...]
    billing: BillingStart
    price_mode: PriceMode
    price_fixed: float
    price_entity: str | None
    targets: Mapping[Period, float]

    @classmethod
    def from_options(
        cls, options: Mapping[str, Any], kind: Kind, *, percent: bool = True
    ) -> Settings:
        """Read the options. Counters only features are dropped for measurements."""
        counter = kind is Kind.SUM
        billing = options.get(CONF_BILLING_YEAR) or {}
        price = (options.get(CONF_PRICE) or {}) if counter else {}
        targets = (options.get(CONF_TARGETS) or {}) if counter else {}
        changes = (options.get(CONF_CHANGES) or []) if counter else []
        return cls(
            kind=kind,
            percent=percent,
            periods=_members(Period, options.get(CONF_PERIODS)),
            comparisons=_members(Basis, options.get(CONF_COMPARISONS)),
            outputs=_members(Output, options.get(CONF_OUTPUTS)),
            extras=_members(Extra, options.get(CONF_EXTRAS)),
            forecast=counter and bool(options.get(CONF_FORECAST)),
            changes=tuple(
                sorted(
                    {date.fromisoformat(change[CONF_CHANGE_DATE]) for change in changes}
                )
            ),
            billing=BillingStart(
                int(billing.get(CONF_BILLING_MONTH, 1)),
                int(billing.get(CONF_BILLING_DAY, 1)),
            ),
            price_mode=PriceMode(price.get(CONF_PRICE_MODE, PriceMode.NONE)),
            price_fixed=float(price.get(CONF_PRICE_FIXED, 0)),
            price_entity=price.get(CONF_PRICE_ENTITY),
            targets={
                Period(period): float(target)
                for period, target in targets.items()
                if target
            },
        )

    @property
    def has_cost(self) -> bool:
        """Return True if cost sensors are wanted."""
        return self.price_mode is PriceMode.FIXED or (
            self.price_mode is PriceMode.ENTITY and self.price_entity is not None
        )

    def sensors(self) -> list[SensorPlan]:
        """Return all sensors, in the order of the options."""
        plans: list[SensorPlan] = []
        for period in self.periods:
            plans.extend(self._period_sensors(period))
        plans.extend(
            SensorPlan(extra.value, metric)
            for extra, metric in _RECORDS.items()
            if extra in self.extras
        )
        return plans

    def _period_sensors(self, period: Period) -> list[SensorPlan]:
        """Return the sensors of one period."""
        key = period.value
        spec = SPECS[period]
        plans = [SensorPlan(key, Metric.VALUE, period)]
        if self.kind is Kind.MEAN:
            plans.append(SensorPlan(f"{key}_minimum", Metric.MINIMUM, period))
            plans.append(SensorPlan(f"{key}_maximum", Metric.MAXIMUM, period))
        for basis in self._bases(period):
            for output in self.outputs:
                if output is Output.CHANGE_PERCENT and not self.percent:
                    continue
                metric, suffix = _OUTPUT_METRICS[output]
                plans.append(
                    SensorPlan(f"{key}_{basis}{suffix}", metric, period, basis)
                )
        if spec.unit is not Unit.DAY:
            plans.extend(
                SensorPlan(f"{key}_{extra}", metric, period)
                for extra, metric in _DAY_EXTRAS.items()
                if extra in self.extras
                # A mean per day only makes sense for counters.
                and (extra is not Extra.DAILY_AVERAGE or self.kind is Kind.SUM)
            )
        if period in YEARLY_PERIODS:
            plans.extend(
                SensorPlan(f"{key}_{extra}", metric, period)
                for extra, metric in _MONTH_EXTRAS.items()
                if extra in self.extras
            )
        if self.has_cost:
            plans.append(SensorPlan(f"{key}_cost", Metric.COST, period))
        if period in self.targets:
            plans.append(
                SensorPlan(f"{key}_target_percent", Metric.TARGET_PERCENT, period)
            )
        if self.forecast and (name := FORECAST_NAMES.get(period)):
            plans.append(SensorPlan(f"{name}_forecast", Metric.FORECAST, period))
            if self.has_cost:
                plans.append(
                    SensorPlan(f"{name}_forecast_cost", Metric.FORECAST_COST, period)
                )
        return plans

    def _bases(self, period: Period) -> list[Basis]:
        """Return the comparisons without duplicates.

        The previous period of a year is the previous year.
        """
        bases: list[Basis] = []
        for basis in Basis:
            if basis not in self.comparisons:
                continue
            if basis is Basis.PREVIOUS_PERIOD and period in YEARLY_PERIODS:
                basis = Basis.PREVIOUS_YEAR
            if basis not in bases:
                bases.append(basis)
        return bases


def _members[T: StrEnum](enum: type[T], values: list[str] | None) -> tuple[T, ...]:
    """Return the chosen members in the order of the enum, unknown ones dropped."""
    chosen = set(values or ())
    return tuple(member for member in enum if member in chosen)
