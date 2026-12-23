"""Texts with real values for the forms, in the language of Home Assistant."""

from collections.abc import Mapping
from datetime import date, datetime
from typing import Self

from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .const import DOMAIN, Kind
from .engine import Reading

# A long table would hide the button to continue.
_MAX_ROWS = 40
_MAX_JUMPS = 5


class Preview:
    """Format values for the description of a form."""

    nothing = "–"

    def __init__(
        self, language: str, names: Mapping[str, str], selectors: Mapping[str, str]
    ) -> None:
        """Initialize."""
        self._english = language.startswith("en")
        self._names = names
        self._selectors = selectors

    @classmethod
    async def async_create(cls, hass: HomeAssistant) -> Self:
        """Load the texts."""
        language = hass.config.language
        return cls(
            language,
            await async_get_translations(hass, language, "entity", {DOMAIN}),
            await async_get_translations(hass, language, "selector", {DOMAIN}),
        )

    def kind(self, kind: Kind) -> str:
        """Return the name of a kind."""
        key = f"component.{DOMAIN}.selector.kind.options.{kind}"
        return self._selectors.get(key, kind.value)

    def name(self, key: str) -> str:
        """Return the name of a sensor."""
        return self._names.get(f"component.{DOMAIN}.entity.sensor.{key}.name", key)

    def number(self, value: float | None, unit: str | None) -> str:
        """Return a value with its unit."""
        if value is None:
            return self.nothing
        # The sum avoids a negative zero.
        number = f"{round(value, 2) + 0.0:.2f}"
        if not self._english:
            number = number.replace(".", ",")
        return f"{number} {unit}" if unit else number

    def date(self, day: date) -> str:
        """Return a date."""
        return day.isoformat() if self._english else day.strftime("%d.%m.%Y")

    def moment(self, timestamp: float) -> str:
        """Return a local date with its time."""
        local: datetime = dt_util.as_local(dt_util.utc_from_timestamp(timestamp))
        return f"{self.date(local.date())} {local:%H:%M}"

    def jumps(self, changes: Mapping[float, float], unit: str | None) -> str:
        """Return a list of the hours which do not count, the latest ones first."""
        latest = sorted(changes.items(), reverse=True)
        lines = [
            f"- {self.moment(start)}: {'+' if change > 0 else ''}"
            f"{self.number(change, unit)}"
            for start, change in latest[:_MAX_JUMPS]
        ]
        if len(latest) > _MAX_JUMPS:
            lines.append("- …")
        return "\n".join(lines)

    def hint(self, changes: Mapping[float, float], unit: str | None) -> str:
        """Return a paragraph about the hours which do not count, if there are any."""
        if not changes:
            return ""
        key = f"component.{DOMAIN}.selector.hint.options.jumps"
        return f"\n\n{self._selectors.get(key, key)}\n\n{self.jumps(changes, unit)}"

    def table(self, rows: list[tuple[str, Reading, str | None]]) -> str:
        """Return the rows of a Markdown table."""
        lines = [
            f"| {self.name(key)} | {self.number(reading.value, unit)} |"
            for key, reading, unit in rows[:_MAX_ROWS]
        ]
        if len(rows) > _MAX_ROWS:
            lines.append("| … | … |")
        return "\n".join(lines)
