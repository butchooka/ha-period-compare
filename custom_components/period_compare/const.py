"""Constants for the Period Compare integration."""

from enum import StrEnum
from typing import Final

DOMAIN: Final = "period_compare"

# Config entry data: describes the source and never changes with the options.
CONF_STATISTIC_ID: Final = "statistic_id"
CONF_OBJECT_ID: Final = "object_id"
CONF_KIND: Final = "kind"
CONF_UNIT: Final = "unit"
CONF_UNIT_CLASS: Final = "unit_class"
CONF_DEVICE_CLASS: Final = "device_class"

# Config entry options: what to calculate.
CONF_PERIODS: Final = "periods"
CONF_COMPARISONS: Final = "comparisons"
CONF_OUTPUTS: Final = "outputs"
CONF_COUNT_JUMPS: Final = "count_jumps"
CONF_EXTRAS: Final = "extras"
CONF_FORECAST: Final = "forecast"
CONF_CHANGES: Final = "changes"
CONF_CHANGE_DATE: Final = "date"
CONF_CHANGE_NOTE: Final = "note"
CONF_BILLING_YEAR: Final = "billing_year"
CONF_BILLING_MONTH: Final = "month"
CONF_BILLING_DAY: Final = "day"
CONF_PRICE: Final = "price"
CONF_PRICE_MODE: Final = "mode"
CONF_PRICE_FIXED: Final = "fixed"
CONF_PRICE_ENTITY: Final = "entity"
CONF_TARGETS: Final = "targets"


class Kind(StrEnum):
    """How the values of a statistic add up."""

    # Counters: the change per hour is summed up.
    SUM = "sum"
    # Measurements: the hourly means are averaged.
    MEAN = "mean"


class PriceMode(StrEnum):
    """Where the price for the cost sensors comes from."""

    NONE = "none"
    FIXED = "fixed"
    ENTITY = "entity"


class Period(StrEnum):
    """Periods a sensor can cover."""

    TODAY = "today"
    YESTERDAY = "yesterday"
    WEEK_TO_DATE = "week_to_date"
    LAST_WEEK = "last_week"
    MONTH_TO_DATE = "month_to_date"
    LAST_MONTH = "last_month"
    QUARTER_TO_DATE = "quarter_to_date"
    LAST_QUARTER = "last_quarter"
    YEAR_TO_DATE = "year_to_date"
    LAST_YEAR = "last_year"
    BILLING_YEAR_TO_DATE = "billing_year_to_date"
    LAST_BILLING_YEAR = "last_billing_year"
    LAST_7_DAYS = "last_7_days"
    LAST_30_DAYS = "last_30_days"
    LAST_365_DAYS = "last_365_days"


class Basis(StrEnum):
    """What a period is compared with."""

    PREVIOUS_PERIOD = "previous_period"
    PREVIOUS_YEAR = "previous_year"
    YEARS_AVERAGE = "years_average"


class Output(StrEnum):
    """Which sensors a comparison creates."""

    REFERENCE = "reference"
    CHANGE = "change"
    CHANGE_PERCENT = "change_percent"


class Extra(StrEnum):
    """Additional sensors."""

    DAILY_AVERAGE = "daily_average"
    HIGHEST_DAY = "highest_day"
    LOWEST_DAY = "lowest_day"
    HIGHEST_MONTH = "highest_month"
    LOWEST_MONTH = "lowest_month"
    RECORD_DAY = "record_day"
    RECORD_MONTH = "record_month"


DEFAULT_PERIODS: Final = [
    Period.MONTH_TO_DATE,
    Period.LAST_MONTH,
    Period.YEAR_TO_DATE,
    Period.LAST_YEAR,
]
DEFAULT_COMPARISONS: Final = [Basis.PREVIOUS_PERIOD, Basis.PREVIOUS_YEAR]
DEFAULT_OUTPUTS: Final = list(Output)

# Years taken into account for the average of several years.
MAX_AVERAGE_YEARS: Final = 10
# An average needs at least this many years, otherwise it is just last year.
MIN_AVERAGE_YEARS: Final = 2

# The forecast factor is never based on fewer days than this.
MIN_FACTOR_DAYS: Final = 14
# After a change of the installation, wait this long before trusting a factor.
MIN_CHANGE_DAYS: Final = 7

ISSUE_SOURCE_MISSING: Final = "source_missing"
ISSUE_SOURCE_INCOMPATIBLE: Final = "source_incompatible"
ISSUE_SOURCE_JUMPS: Final = "source_jumps"
