"""Keep the hourly series up to date and calculate all sensors from it."""

from datetime import date, datetime, timedelta, tzinfo
import logging
from typing import override

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, EntityStateAttribute
from homeassistant.core import Event, HomeAssistant, callback, valid_entity_id
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_COUNT_JUMPS,
    CONF_DEVICE_CLASS,
    CONF_KIND,
    CONF_STATISTIC_ID,
    CONF_UNIT,
    CONF_UNIT_CLASS,
    DOMAIN,
    ISSUE_SOURCE_INCOMPATIBLE,
    ISSUE_SOURCE_JUMPS,
    ISSUE_SOURCE_MISSING,
    Kind,
    PriceMode,
)
from .engine import Calculator, PriceSeries, Reading, earliest_needed
from .plan import Settings
from .preview import Preview
from .price import price_factor
from .series import HourlySeries
from .source import SourceReader, UnsupportedSourceError, async_describe

_LOGGER = logging.getLogger(__name__)

# Read everything again once per night, so corrections of old statistics show up.
_RELOAD_HOUR = 3

type PeriodCompareConfigEntry = ConfigEntry[PeriodCompareCoordinator]


class PeriodCompareCoordinator(DataUpdateCoordinator[dict[str, Reading]]):
    """Calculate the sensors of one config entry."""

    config_entry: PeriodCompareConfigEntry

    def __init__(self, hass: HomeAssistant, entry: PeriodCompareConfigEntry) -> None:
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            # Without a change, no state is written and nothing is recorded.
            always_update=False,
        )
        self.statistic_id: str = entry.data[CONF_STATISTIC_ID]
        self.unit: str | None = entry.data[CONF_UNIT]
        self.settings = Settings.from_options(
            entry.options,
            Kind(entry.data[CONF_KIND]),
            percent=has_real_zero(entry.data[CONF_DEVICE_CLASS]),
        )
        self.device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )
        self._reader = SourceReader(
            hass,
            self.statistic_id,
            self.settings.kind,
            entry.data[CONF_UNIT_CLASS],
            self.unit,
            count_jumps=entry.options.get(CONF_COUNT_JUMPS, False),
        )
        self._series: HourlySeries | None = None
        self._loaded: tuple[date, tzinfo] | None = None
        self._prices: HourlySeries | None = None
        self._prices_loaded: tuple[date, tzinfo] | None = None
        self._reported: dict[float, float] | None = None

    @property
    def ignored_hours(self) -> dict[str, float]:
        """Return start and change of the hours which do not count."""
        return {
            dt_util.utc_from_timestamp(start).isoformat(): change
            for start, change in (self._reported or {}).items()
        }

    @callback
    def async_statistics_generated(self, _event: Event) -> None:
        """Update as soon as the recorder has written a new hour."""
        self.config_entry.async_create_task(
            self.hass, self.async_request_refresh(), f"{DOMAIN} hourly update"
        )

    @override
    async def _async_update_data(self) -> dict[str, Reading]:
        """Read the new hours and calculate."""
        await self._async_check_source()
        now = dt_util.now()
        series = await self._async_series(now)
        await self._async_report_jumps(series.ignored)
        calculator = Calculator(
            self.settings, series, now, await self._async_price(now, series)
        )
        return await self.hass.async_add_executor_job(calculator.run)

    async def _async_check_source(self) -> None:
        """Raise if the source cannot be used any more."""
        try:
            source = await async_describe(self.hass, self.statistic_id)
        except UnsupportedSourceError:
            problem = ISSUE_SOURCE_INCOMPATIBLE
        else:
            if source is None:
                problem = ISSUE_SOURCE_MISSING
            elif source.kind is self.settings.kind and source.can_show(self.unit):
                for issue in (ISSUE_SOURCE_INCOMPATIBLE, ISSUE_SOURCE_MISSING):
                    ir.async_delete_issue(self.hass, DOMAIN, self._issue_id(issue))
                return
            else:
                problem = ISSUE_SOURCE_INCOMPATIBLE
        # A renamed or new entity gets its statistics within the next hour.
        if problem is ISSUE_SOURCE_INCOMPATIBLE or not self._entity_exists():
            self._create_issue(problem)
        raise UpdateFailed(
            translation_domain=DOMAIN,
            translation_key=problem,
            translation_placeholders={"statistic_id": self.statistic_id},
        )

    def _issue_id(self, issue: str) -> str:
        """Return the ID of a repair issue of this entry."""
        return f"{issue}_{self.config_entry.entry_id}"

    def _entity_exists(self) -> bool:
        """Return True if the source still exists as an entity."""
        return valid_entity_id(self.statistic_id) and (
            er.async_get(self.hass).async_get(self.statistic_id) is not None
            or self.hass.states.get(self.statistic_id) is not None
        )

    def _create_issue(
        self,
        issue: str,
        severity: ir.IssueSeverity = ir.IssueSeverity.ERROR,
        **placeholders: str,
    ) -> None:
        """Tell the user about a problem of the source."""
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._issue_id(issue),
            config_entry_id=self.config_entry.entry_id,
            is_fixable=False,
            severity=severity,
            translation_key=issue,
            translation_placeholders={
                "name": self.config_entry.title,
                "statistic_id": self.statistic_id,
                **placeholders,
            },
        )

    async def _async_report_jumps(self, ignored: dict[float, float]) -> None:
        """List the hours which do not count, so other numbers are no surprise."""
        if ignored == self._reported:
            return
        self._reported = dict(ignored)
        if not ignored:
            ir.async_delete_issue(self.hass, DOMAIN, self._issue_id(ISSUE_SOURCE_JUMPS))
            return
        preview = await Preview.async_create(self.hass)
        self._create_issue(
            ISSUE_SOURCE_JUMPS,
            ir.IssueSeverity.WARNING,
            jumps=preview.jumps(ignored, self.unit),
        )

    async def _async_series(self, now: datetime) -> HourlySeries:
        """Return the hourly series including the last hour."""
        zone = dt_util.get_default_time_zone()
        loaded = ((now - timedelta(hours=_RELOAD_HOUR)).date(), zone)
        if self._series is not None and len(self._series) and self._loaded == loaded:
            await self._reader.async_append(self._series, now)
            return self._series
        self._series = await self._reader.async_load(
            earliest_needed(self.settings, now), now, zone
        )
        self._loaded = loaded
        return self._series

    async def _async_price(
        self, now: datetime, series: HourlySeries
    ) -> PriceSeries | None:
        """Return the prices, with their history if the entity has statistics."""
        entity_id = self.settings.price_entity
        if self.settings.price_mode is not PriceMode.ENTITY or entity_id is None:
            return None
        state = self.hass.states.get(entity_id)
        attributes = state.attributes if state else {}
        factor = price_factor(
            attributes.get(EntityStateAttribute.UNIT_OF_MEASUREMENT), self.unit
        )
        current: float | None = None
        if state and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            try:
                current = float(state.state) * factor
            except ValueError:
                _LOGGER.warning("The price %s is not a number", entity_id)

        prices = await self._async_price_series(entity_id, now, series)
        return PriceSeries(
            current,
            {start: price * factor for start, price in prices.everything()}
            if prices
            else {},
        )

    async def _async_price_series(
        self, entity_id: str, now: datetime, series: HourlySeries
    ) -> HourlySeries | None:
        """Return the recorded prices, None if the entity has no statistics."""
        try:
            source = await async_describe(self.hass, entity_id)
        except UnsupportedSourceError:
            source = None
        if source is None or source.kind is not Kind.MEAN or series.first is None:
            return None
        reader = SourceReader(
            self.hass, entity_id, Kind.MEAN, source.unit_class, source.unit
        )
        if self._prices is not None and self._prices_loaded == self._loaded:
            await reader.async_append(self._prices, now)
            return self._prices
        prices = await reader.async_load(
            dt_util.utc_from_timestamp(series.first), now, now.tzinfo or dt_util.UTC
        )
        # Without prices yet, look again next time.
        self._prices = prices if len(prices) else None
        self._prices_loaded = self._loaded
        return self._prices


def has_real_zero(device_class: str | None) -> bool:
    """Return True if percentages make sense, 20 °C is not twice as warm as 10 °C."""
    return device_class != "temperature"
