"""Read a source from the long-term statistics of the recorder."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from typing import Any

from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import (
    UNIT_CLASS_TO_UNIT_CONVERTER,
    async_list_statistic_ids,
    statistics_during_period,
)
from homeassistant.components.sensor import DEVICE_CLASS_UNITS, SensorDeviceClass
from homeassistant.const import EntityStateAttribute, UnitOfEnergy, UnitOfVolume
from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.helpers.recorder import get_instance
from homeassistant.util import dt as dt_util

from .const import Kind
from .jumps import find_jumps
from .series import HourlySeries, HourRow

# Used for statistics which do not belong to an entity.
_DEVICE_CLASS_OF_UNIT_CLASS = {
    "energy": SensorDeviceClass.ENERGY,
    "power": SensorDeviceClass.POWER,
    "temperature": SensorDeviceClass.TEMPERATURE,
    "volume": SensorDeviceClass.VOLUME,
}

# Statistics exist since 2021, imported ones can be older.
_FIRST_YEAR = 2000

# More than any house needs in one hour. Other units have no such limit.
_HOURLY_LIMITS: dict[str | None, tuple[float, str]] = {
    "energy": (50, UnitOfEnergy.KILO_WATT_HOUR),
    "volume": (20, UnitOfVolume.CUBIC_METERS),
}


class UnsupportedSourceError(Exception):
    """The statistic has no values which can be added up or averaged."""


@dataclass(frozen=True, slots=True)
class Source:
    """Properties of a statistic."""

    statistic_id: str
    name: str
    kind: Kind
    unit: str | None
    unit_class: str | None
    device_class: SensorDeviceClass | None

    def can_show(self, unit: str | None) -> bool:
        """Return True if the values can be converted to the unit."""
        if unit == self.unit:
            return True
        converter = UNIT_CLASS_TO_UNIT_CONVERTER.get(self.unit_class)
        return converter is not None and {unit, self.unit} <= converter.VALID_UNITS


async def async_describe(hass: HomeAssistant, statistic_id: str) -> Source | None:
    """Return the properties of a statistic, None if there is no such statistic."""
    found = await async_list_statistic_ids(hass, {statistic_id})
    metadata: dict[str, Any] | None = next(
        (item for item in found if item["statistic_id"] == statistic_id), None
    )
    if metadata is None:
        return None
    if metadata["has_sum"]:
        kind = Kind.SUM
    elif metadata["mean_type"] == StatisticMeanType.ARITHMETIC:
        kind = Kind.MEAN
    else:
        raise UnsupportedSourceError
    unit = metadata["display_unit_of_measurement"]
    state = hass.states.get(statistic_id) if valid_entity_id(statistic_id) else None
    return Source(
        statistic_id=statistic_id,
        name=(state.name if state else None) or metadata["name"] or statistic_id,
        kind=kind,
        unit=unit,
        unit_class=metadata["unit_class"],
        device_class=_device_class(
            state.attributes.get(EntityStateAttribute.DEVICE_CLASS) if state else None,
            metadata["unit_class"],
            unit,
        ),
    )


def _device_class(
    name: str | None, unit_class: str | None, unit: str | None
) -> SensorDeviceClass | None:
    """Return the device class, if it fits the unit."""
    try:
        device_class = SensorDeviceClass(name) if name else None
    except ValueError:
        device_class = None
    if device_class is None and unit_class is not None:
        device_class = _DEVICE_CLASS_OF_UNIT_CLASS.get(unit_class)
    if device_class is None or device_class is SensorDeviceClass.MONETARY:
        return device_class
    return device_class if unit in DEVICE_CLASS_UNITS.get(device_class, ()) else None


def _hourly_limit(unit_class: str | None, unit: str | None) -> float | None:
    """Return the largest change per hour which can be real."""
    if unit_class not in _HOURLY_LIMITS:
        return None
    limit, limit_unit = _HOURLY_LIMITS[unit_class]
    converter = UNIT_CLASS_TO_UNIT_CONVERTER[unit_class]
    return converter.convert(limit, limit_unit, unit)


class SourceReader:
    """Read hourly statistics in the database executor."""

    def __init__(
        self,
        hass: HomeAssistant,
        statistic_id: str,
        kind: Kind,
        unit_class: str | None,
        unit: str | None,
        *,
        count_jumps: bool = False,
    ) -> None:
        """Initialize."""
        self._hass = hass
        self._statistic_id = statistic_id
        self._kind = kind
        self._units = {unit_class: unit} if unit_class and unit else None
        self._limit = (
            _hourly_limit(unit_class, unit)
            if kind is Kind.SUM and not count_jumps
            else None
        )

    async def async_load(
        self, start: datetime | None, end: datetime, zone: tzinfo
    ) -> HourlySeries:
        """Read everything since the start, or the complete history."""
        series = HourlySeries(self._kind, zone)
        for chunk_start, chunk_end in _chunks(start, end):
            await self._async_read(series, chunk_start, chunk_end)
        await self._async_ignore_jumps(series)
        return series

    async def async_append(self, series: HourlySeries, end: datetime) -> None:
        """Read the hours which were added since the last time."""
        if series.end is not None:
            await self._async_read(series, dt_util.utc_from_timestamp(series.end), end)
            await self._async_ignore_jumps(series)

    async def _async_ignore_jumps(self, series: HourlySeries) -> None:
        """Leave out changes which cannot be real."""
        if self._limit is not None:
            series.ignore(
                await get_instance(self._hass).async_add_executor_job(
                    find_jumps, series.everything(), self._limit
                )
            )

    async def _async_read(
        self, series: HourlySeries, start: datetime, end: datetime
    ) -> None:
        """Read a range into the series."""
        await get_instance(self._hass).async_add_executor_job(
            self._read, series, start, end
        )

    def _read(self, series: HourlySeries, start: datetime, end: datetime) -> None:
        """Query the recorder, runs in the database executor."""
        result = statistics_during_period(
            self._hass,
            start,
            end,
            {self._statistic_id},
            "hour",
            self._units,
            {"change"} if self._kind is Kind.SUM else {"mean", "min", "max"},
        )
        series.extend(self._rows(result.get(self._statistic_id, [])))

    def _rows(self, rows: list[Any]) -> Iterator[HourRow]:
        """Convert the rows of the recorder, hours without a value are skipped."""
        if self._kind is Kind.SUM:
            for row in rows:
                if (change := row["change"]) is not None:
                    yield HourRow(row["start"], change)
            return
        for row in rows:
            if (mean := row["mean"]) is not None:
                yield HourRow(row["start"], mean, row["min"], row["max"])


def _chunks(
    start: datetime | None, end: datetime
) -> Iterator[tuple[datetime, datetime]]:
    """Split a long range into years, so no query returns too many rows."""
    end = end.astimezone(UTC)
    current = start.astimezone(UTC) if start else datetime.fromtimestamp(0, UTC)
    while current < end:
        year = max(current.year + 1, _FIRST_YEAR)
        limit = min(datetime(year, 1, 1, tzinfo=UTC), end)
        yield current, limit
        current = limit
