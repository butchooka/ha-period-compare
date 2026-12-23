"""Config, options, and reconfigure flow of the Period Compare integration."""

from collections.abc import Mapping
from typing import Any, override

import probatio

from homeassistant import data_entry_flow
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryBaseFlow,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    DateSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    ObjectSelector,
    ObjectSelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    StatisticSelector,
    TextSelector,
)
from homeassistant.util import dt as dt_util, slugify

from .const import (
    CONF_BILLING_DAY,
    CONF_BILLING_MONTH,
    CONF_BILLING_YEAR,
    CONF_CHANGE_DATE,
    CONF_CHANGE_NOTE,
    CONF_CHANGES,
    CONF_COMPARISONS,
    CONF_COUNT_JUMPS,
    CONF_DEVICE_CLASS,
    CONF_EXTRAS,
    CONF_FORECAST,
    CONF_KIND,
    CONF_OBJECT_ID,
    CONF_OUTPUTS,
    CONF_PERIODS,
    CONF_PRICE,
    CONF_PRICE_ENTITY,
    CONF_PRICE_FIXED,
    CONF_PRICE_MODE,
    CONF_STATISTIC_ID,
    CONF_TARGETS,
    CONF_UNIT,
    CONF_UNIT_CLASS,
    DEFAULT_COMPARISONS,
    DEFAULT_OUTPUTS,
    DEFAULT_PERIODS,
    DOMAIN,
    Basis,
    Extra,
    Kind,
    Output,
    Period,
    PriceMode,
)
from .coordinator import has_real_zero
from .engine import Calculator, PriceSeries
from .plan import BILLING_PERIODS, FORECAST_NAMES, Metric, Settings
from .preview import Preview
from .series import HourlySeries
from .source import Source, SourceReader, UnsupportedSourceError, async_describe
from .spans import SPECS, YEARLY_PERIODS, Clock, Unit, current_span, floor_hour


def _choices(options: list[str], translation_key: str) -> SelectSelector:
    """Return a list of check boxes."""
    return SelectSelector(
        SelectSelectorConfig(
            options=options,
            multiple=True,
            mode=SelectSelectorMode.LIST,
            translation_key=translation_key,
        )
    )


def _number(
    minimum: float, maximum: float | None = None, unit: str | None = None
) -> NumberSelector:
    """Return an input for a number."""
    config = NumberSelectorConfig(min=minimum, step="any", mode=NumberSelectorMode.BOX)
    if maximum is not None:
        config["max"] = maximum
        config["step"] = 1
    if unit:
        config["unit_of_measurement"] = unit
    return NumberSelector(config)


PERIODS_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_PERIODS, default=list(DEFAULT_PERIODS)): _choices(
            list(Period), "period"
        ),
        probatio.Optional(CONF_COMPARISONS, default=list(DEFAULT_COMPARISONS)): (
            _choices(list(Basis), "comparison")
        ),
        probatio.Optional(CONF_OUTPUTS, default=list(DEFAULT_OUTPUTS)): _choices(
            list(Output), "output"
        ),
    }
)


# This is only a question if there are any.
JUMPS_FIELD = {probatio.Optional(CONF_COUNT_JUMPS, default=False): BooleanSelector()}

# The frontend has no initial value for a required statistic selector and would show
# an empty form. So the field is optional, and the step checks that it is filled.
SOURCE_FIELD = probatio.Optional(CONF_STATISTIC_ID)


class _SettingsFlow(ConfigEntryBaseFlow):
    """Steps which the config flow and the options flow have in common."""

    _source: Source
    _series: HourlySeries
    # Hours whose change cannot be real
    _jumps: dict[float, float]
    _options: dict[str, Any]

    async def _async_prepare(self, source: Source) -> None:
        """Read the complete history, to show real numbers in the next steps."""
        self._source = source
        reader = SourceReader(
            self.hass, source.statistic_id, source.kind, source.unit_class, source.unit
        )
        self._series = await reader.async_load(
            None, dt_util.now(), dt_util.get_default_time_zone()
        )
        self._jumps = dict(self._series.ignored)
        self._apply_jumps()

    @callback
    def _apply_jumps(self) -> None:
        """Count the jumps or leave them out, as the options say."""
        self._series.restore()
        if not self._options.get(CONF_COUNT_JUMPS):
            self._series.ignore(self._jumps)

    async def _async_periods_form(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Choose periods and comparisons."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_PERIODS]:
                self._options = {**self._options, **user_input}
                self._apply_jumps()
                return await self.async_step_extras()
            errors[CONF_PERIODS] = "no_periods"
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                PERIODS_SCHEMA.extend(JUMPS_FIELD) if self._jumps else PERIODS_SCHEMA,
                user_input or self._options,
            ),
            errors=errors,
            description_placeholders=await self._async_source_placeholders(),
            last_step=False,
        )

    async def _async_source_placeholders(self) -> dict[str, str]:
        """Describe the source with real values."""
        source = self._source
        preview = await Preview.async_create(self.hass)
        state = self.hass.states.get(source.statistic_id)
        try:
            current = float(state.state) if state else None
        except ValueError:
            current = None
        first = self._series.first
        now = dt_util.now()
        span = current_span(Period.LAST_MONTH, Clock(now, floor_hour(now)))
        return {
            "source": source.name,
            "kind": preview.kind(source.kind),
            "current": preview.number(current, source.unit),
            "data_since": (
                preview.date(dt_util.as_local(dt_util.utc_from_timestamp(first)).date())
                if first
                else preview.nothing
            ),
            "last_month": preview.number(self._series.value(span), source.unit),
            "hint": preview.hint(self._jumps, source.unit),
        }

    async def async_step_extras(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose forecast, price, targets, and additional sensors."""
        errors: dict[str, str] = {}
        if user_input is not None:
            price = user_input.get(CONF_PRICE, {})
            mode = price.get(CONF_PRICE_MODE)
            if (mode == PriceMode.FIXED and price.get(CONF_PRICE_FIXED) is None) or (
                mode == PriceMode.ENTITY and not price.get(CONF_PRICE_ENTITY)
            ):
                errors["base"] = "no_price"
            else:
                kept: dict[str, Any] = {
                    key: self._options[key]
                    for key in (
                        CONF_PERIODS,
                        CONF_COMPARISONS,
                        CONF_OUTPUTS,
                        CONF_COUNT_JUMPS,
                    )
                    if key in self._options
                }
                self._options = {**kept, **user_input}
                return await self.async_step_preview()
        schema = self._extras_schema()
        if not schema.schema:
            return await self.async_step_preview()
        return self.async_show_form(
            step_id="extras",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or self._options
            ),
            errors=errors,
            last_step=False,
        )

    def _extras_schema(self) -> probatio.Schema:
        """Offer only what fits the source and the selected periods."""
        periods = {Period(period) for period in self._options[CONF_PERIODS]}
        counter = self._source.kind is Kind.SUM
        unit = self._source.unit or ""
        currency = self.hass.config.currency
        fields: dict[probatio.Marker, Any] = {}

        running = [period for period in FORECAST_NAMES if period in periods]
        if counter and running:
            fields[probatio.Required(CONF_FORECAST, default=True)] = BooleanSelector()
            fields[
                data_entry_flow.Optional(
                    CONF_CHANGES, visible={"field": CONF_FORECAST, "value": True}
                )
            ] = ObjectSelector(
                ObjectSelectorConfig(
                    fields={
                        CONF_CHANGE_DATE: {
                            "required": True,
                            "selector": DateSelector(),
                        },
                        CONF_CHANGE_NOTE: {"selector": TextSelector()},
                    },
                    multiple=True,
                    label_field=CONF_CHANGE_DATE,
                    description_field=CONF_CHANGE_NOTE,
                    translation_key="changes",
                )
            )

        extras = [
            extra.value
            for extra in Extra
            if (counter or extra is not Extra.DAILY_AVERAGE)
            and (
                extra in (Extra.RECORD_DAY, Extra.RECORD_MONTH)
                or (
                    extra in (Extra.HIGHEST_MONTH, Extra.LOWEST_MONTH)
                    and periods & YEARLY_PERIODS
                )
                or (
                    extra in (Extra.DAILY_AVERAGE, Extra.HIGHEST_DAY, Extra.LOWEST_DAY)
                    and any(SPECS[period].unit is not Unit.DAY for period in periods)
                )
            )
        ]
        fields[probatio.Optional(CONF_EXTRAS, default=[])] = _choices(extras, "extra")

        if periods & BILLING_PERIODS:
            fields[probatio.Required(CONF_BILLING_YEAR)] = data_entry_flow.section(
                probatio.Schema(
                    {
                        probatio.Required(CONF_BILLING_MONTH, default=1): _number(
                            1, 12
                        ),
                        probatio.Required(CONF_BILLING_DAY, default=1): _number(1, 31),
                    }
                )
            )
        if counter:
            fields[probatio.Required(CONF_PRICE)] = data_entry_flow.section(
                probatio.Schema(
                    {
                        probatio.Required(
                            CONF_PRICE_MODE, default=PriceMode.NONE.value
                        ): SelectSelector(
                            SelectSelectorConfig(
                                options=list(PriceMode), translation_key="price_mode"
                            )
                        ),
                        data_entry_flow.Optional(
                            CONF_PRICE_FIXED,
                            visible={
                                "field": CONF_PRICE_MODE,
                                "value": PriceMode.FIXED.value,
                            },
                        ): _number(0, unit=f"{currency}/{unit}" if unit else currency),
                        data_entry_flow.Optional(
                            CONF_PRICE_ENTITY,
                            visible={
                                "field": CONF_PRICE_MODE,
                                "value": PriceMode.ENTITY.value,
                            },
                        ): EntitySelector(
                            EntitySelectorConfig(
                                domain=["sensor", "input_number", "number"]
                            )
                        ),
                    }
                ),
                {"collapsed": self._price_mode() is PriceMode.NONE},
            )
            fields[probatio.Required(CONF_TARGETS)] = data_entry_flow.section(
                probatio.Schema(
                    {
                        probatio.Optional(period.value): _number(0, unit=unit or None)
                        for period in Period
                        if period in periods
                    }
                ),
                {"collapsed": not self._options.get(CONF_TARGETS)},
            )
        return probatio.Schema(fields)

    def _price_mode(self) -> PriceMode:
        """Return the price mode chosen so far."""
        price = self._options.get(CONF_PRICE) or {}
        return PriceMode(price.get(CONF_PRICE_MODE, PriceMode.NONE))

    async def async_step_preview(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the calculated values before anything is created."""
        if user_input is not None:
            return self._async_finish()
        settings = Settings.from_options(
            self._options,
            self._source.kind,
            percent=has_real_zero(self._source.device_class),
        )
        now = dt_util.now()
        price = self._preview_price(settings)
        readings = await self.hass.async_add_executor_job(
            Calculator(settings, self._series, now, price).run
        )
        preview = await Preview.async_create(self.hass)
        plans = settings.sensors()
        return self.async_show_form(
            step_id="preview",
            data_schema=probatio.Schema({}),
            description_placeholders={
                "count": str(len(plans)),
                "table": preview.table(
                    [
                        (plan.key, readings[plan.key], self._preview_unit(plan.metric))
                        for plan in plans
                    ]
                ),
            },
            last_step=True,
        )

    def _preview_price(self, settings: Settings) -> PriceSeries | None:
        """Return the current price, the history is only read after the setup."""
        if settings.price_entity is None:
            return None
        state = self.hass.states.get(settings.price_entity)
        try:
            return PriceSeries(float(state.state) if state else None)
        except ValueError:
            return PriceSeries(None)

    def _preview_unit(self, metric: Metric) -> str | None:
        """Return the unit of a value in the preview."""
        if metric in (Metric.CHANGE_PERCENT, Metric.TARGET_PERCENT):
            return "%"
        if metric in (Metric.COST, Metric.FORECAST_COST):
            return self.hass.config.currency
        return self._source.unit

    @callback
    def _async_finish(self) -> ConfigFlowResult:
        """Store the result."""
        raise NotImplementedError


class PeriodCompareConfigFlow(_SettingsFlow, ConfigFlow, domain=DOMAIN):
    """Choose a source and what to calculate from it."""

    VERSION = 1
    MINOR_VERSION = 1

    def __init__(self) -> None:
        """Initialize."""
        self._options = {}
        self._title = ""

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> PeriodCompareOptionsFlow:
        """Return the options flow."""
        return PeriodCompareOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the source."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if statistic_id := user_input.get(CONF_STATISTIC_ID):
                self._async_abort_entries_match({CONF_STATISTIC_ID: statistic_id})
            source, error = await self._async_find(statistic_id)
            if source is not None:
                self._title = user_input.get(CONF_NAME) or source.name
                await self._async_prepare(source)
                return await self.async_step_periods()
            errors[CONF_STATISTIC_ID] = error
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(
                    {
                        SOURCE_FIELD: StatisticSelector(),
                        probatio.Optional(CONF_NAME): TextSelector(),
                    }
                ),
                user_input,
            ),
            errors=errors,
            last_step=False,
        )

    async def _async_find(self, statistic_id: str | None) -> tuple[Source | None, str]:
        """Return the source or an error."""
        if not statistic_id:
            return None, "no_source"
        try:
            source = await async_describe(self.hass, statistic_id)
        except UnsupportedSourceError:
            return None, "unsupported_statistic"
        return source, "" if source else "no_statistic"

    async def async_step_periods(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose periods and comparisons."""
        return await self._async_periods_form("periods", user_input)

    @callback
    @override
    def _async_finish(self) -> ConfigFlowResult:
        """Create the entry."""
        return self.async_create_entry(
            title=self._title,
            data={
                **_source_data(self._source),
                CONF_OBJECT_ID: slugify(self._title),
            },
            options=self._options,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose another source, for example after replacing a device."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            statistic_id = user_input.get(CONF_STATISTIC_ID)
            if statistic_id and statistic_id != entry.data[CONF_STATISTIC_ID]:
                self._async_abort_entries_match({CONF_STATISTIC_ID: statistic_id})
            source, error = await self._async_find(statistic_id)
            if source is not None and source.kind != entry.data[CONF_KIND]:
                source, error = None, "other_kind"
            if source is not None:
                data = _source_data(source)
                if source.can_show(entry.data[CONF_UNIT]):
                    # Keep the unit, so the sensors do not change theirs.
                    data[CONF_UNIT] = entry.data[CONF_UNIT]
                return self.async_update_reload_and_abort(entry, data_updates=data)
            errors[CONF_STATISTIC_ID] = error
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema({SOURCE_FIELD: StatisticSelector()}),
                user_input or entry.data,
            ),
            errors=errors,
            description_placeholders={"name": entry.title},
        )


class PeriodCompareOptionsFlow(_SettingsFlow, OptionsFlowWithReload):
    """Change what is calculated."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose periods and comparisons."""
        if user_input is None:
            entry = self.config_entry
            source = await self._async_current_source(entry.data)
            if source is None:
                return self.async_abort(reason="source_missing")
            self._options = dict(entry.options)
            await self._async_prepare(source)
        return await self._async_periods_form("init", user_input)

    async def _async_current_source(self, data: Mapping[str, Any]) -> Source | None:
        """Return the source with the stored unit."""
        try:
            source = await async_describe(self.hass, data[CONF_STATISTIC_ID])
        except UnsupportedSourceError:
            return None
        if source is None or source.kind != data[CONF_KIND]:
            return None
        return Source(
            statistic_id=source.statistic_id,
            name=source.name,
            kind=source.kind,
            unit=data[CONF_UNIT],
            unit_class=data[CONF_UNIT_CLASS],
            device_class=data[CONF_DEVICE_CLASS],
        )

    @callback
    @override
    def _async_finish(self) -> ConfigFlowResult:
        """Store the options, this reloads the entry."""
        return self.async_create_entry(data=self._options)


def _source_data(source: Source) -> dict[str, Any]:
    """Return the entry data which describe the source."""
    return {
        CONF_STATISTIC_ID: source.statistic_id,
        CONF_KIND: source.kind.value,
        CONF_UNIT: source.unit,
        CONF_UNIT_CLASS: source.unit_class,
        CONF_DEVICE_CLASS: source.device_class.value if source.device_class else None,
    }
