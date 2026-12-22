"""Fill the repetitive parts of the translation files.

There is one name per sensor, and there are many combinations of period and value.
The steps of the options flow are the same as those of the config flow. This script
writes both, everything else is maintained by hand in translations/*.json.

    python scripts/update_translations.py          update the files
    python scripts/update_translations.py --check  fail if they are not up to date
"""

import json
from pathlib import Path
import sys
from typing import Any

FOLDER = Path(__file__).parents[1] / "custom_components" / "period_compare"

PERIODS = {
    "today": ("Today", "Heute"),
    "yesterday": ("Yesterday", "Gestern"),
    "week_to_date": ("This week", "Diese Woche"),
    "last_week": ("Last week", "Letzte Woche"),
    "month_to_date": ("This month", "Dieser Monat"),
    "last_month": ("Last month", "Letzter Monat"),
    "quarter_to_date": ("This quarter", "Dieses Quartal"),
    "last_quarter": ("Last quarter", "Letztes Quartal"),
    "year_to_date": ("This year", "Dieses Jahr"),
    "last_year": ("Last year", "Letztes Jahr"),
    "billing_year_to_date": ("This billing year", "Dieses Abrechnungsjahr"),
    "last_billing_year": ("Last billing year", "Letztes Abrechnungsjahr"),
    "last_7_days": ("Last 7 days", "Letzte 7 Tage"),
    "last_30_days": ("Last 30 days", "Letzte 30 Tage"),
    "last_365_days": ("Last 365 days", "Letzte 365 Tage"),
}
FORECASTS = {
    "week": ("Forecast for this week", "Prognose diese Woche"),
    "month": ("Forecast for this month", "Prognose dieser Monat"),
    "quarter": ("Forecast for this quarter", "Prognose dieses Quartal"),
    "year": ("Forecast for this year", "Prognose dieses Jahr"),
    "billing_year": (
        "Forecast for this billing year",
        "Prognose dieses Abrechnungsjahr",
    ),
}
# Suffix of the key, text after the name of the period, icon
VALUES = {
    "": ("", "", None),
    "_minimum": (", minimum", ", Minimum", "mdi:arrow-collapse-down"),
    "_maximum": (", maximum", ", Maximum", "mdi:arrow-collapse-up"),
    "_previous_period": (", previous period", ", Vorperiode", "mdi:history"),
    "_previous_period_change": (
        ", change from previous period",
        ", Änderung zur Vorperiode",
        "mdi:plus-minus-variant",
    ),
    "_previous_period_change_percent": (
        ", change from previous period in percent",
        ", Änderung zur Vorperiode in Prozent",
        "mdi:percent-outline",
    ),
    "_previous_year": (", previous year", ", Vorjahr", "mdi:history"),
    "_previous_year_change": (
        ", change from previous year",
        ", Änderung zum Vorjahr",
        "mdi:plus-minus-variant",
    ),
    "_previous_year_change_percent": (
        ", change from previous year in percent",
        ", Änderung zum Vorjahr in Prozent",
        "mdi:percent-outline",
    ),
    "_years_average": (
        ", average of several years",
        ", Mehrjahresmittel",
        "mdi:chart-bell-curve-cumulative",
    ),
    "_years_average_change": (
        ", change from average of several years",
        ", Änderung zum Mehrjahresmittel",
        "mdi:plus-minus-variant",
    ),
    "_years_average_change_percent": (
        ", change from average of several years in percent",
        ", Änderung zum Mehrjahresmittel in Prozent",
        "mdi:percent-outline",
    ),
    "_daily_average": (
        ", average per day",
        ", Durchschnitt pro Tag",
        "mdi:calendar-today",
    ),
    "_highest_day": (", highest day", ", höchster Tag", "mdi:trending-up"),
    "_lowest_day": (", lowest day", ", niedrigster Tag", "mdi:trending-down"),
    "_highest_month": (", highest month", ", höchster Monat", "mdi:trending-up"),
    "_lowest_month": (", lowest month", ", niedrigster Monat", "mdi:trending-down"),
    "_cost": (", monetary value", ", Geldwert", "mdi:cash"),
    "_target_percent": (
        ", target reached",
        ", Ziel erreicht",
        "mdi:bullseye-arrow",
    ),
}
RECORDS = {
    "record_day": ("Record day", "Rekordtag", "mdi:trophy"),
    "record_month": ("Record month", "Rekordmonat", "mdi:trophy"),
}
PERIOD_ICON = "mdi:calendar-range"
FORECAST_ICON = "mdi:crystal-ball"
SHARED_STEPS = ("extras", "preview")


def sensors() -> dict[str, tuple[str, str, str]]:
    """Return English name, German name, and icon of every possible sensor."""
    result = {}
    for period, names in PERIODS.items():
        for suffix, (english, german, icon) in VALUES.items():
            result[period + suffix] = (
                names[0] + english,
                names[1] + german,
                icon or PERIOD_ICON,
            )
    for unit, names in FORECASTS.items():
        result[f"{unit}_forecast"] = (*names, FORECAST_ICON)
        result[f"{unit}_forecast_cost"] = (
            f"{names[0]}, monetary value",
            f"{names[1]}, Geldwert",
            "mdi:cash-clock",
        )
    result.update(RECORDS)
    return dict(sorted(result.items()))


def updated(path: Path, language: int) -> str:
    """Return the new content of a translation file."""
    content: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    steps = content["config"]["step"]
    content["options"]["step"] = {
        "init": steps["periods"],
        **{step: steps[step] for step in SHARED_STEPS},
    }
    content["options"]["error"] = {
        key: content["config"]["error"][key] for key in ("no_periods", "no_price")
    }
    content["entity"] = {
        "sensor": {key: {"name": names[language]} for key, names in sensors().items()}
    }
    return dump(content)


def dump(content: dict[str, Any]) -> str:
    """Return formatted JSON."""
    return json.dumps(content, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    """Update or check all files."""
    files = {
        FOLDER / "translations" / "en.json": updated(
            FOLDER / "translations" / "en.json", 0
        ),
        FOLDER / "translations" / "de.json": updated(
            FOLDER / "translations" / "de.json", 1
        ),
        FOLDER / "icons.json": dump(
            {
                "entity": {
                    "sensor": {
                        key: {"default": names[2]} for key, names in sensors().items()
                    }
                }
            }
        ),
    }
    outdated = [
        path
        for path, content in files.items()
        if not path.exists() or path.read_text(encoding="utf-8") != content
    ]
    if "--check" in sys.argv:
        for path in outdated:
            print(f"{path.name} is not up to date")
        return bool(outdated)
    for path in outdated:
        path.write_text(files[path], encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
