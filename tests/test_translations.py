"""Test that both languages are complete."""

import json
from pathlib import Path
import subprocess
import sys
from typing import Any

from custom_components.period_compare.const import (
    Basis,
    Extra,
    Kind,
    Output,
    Period,
    PriceMode,
)
from custom_components.period_compare.plan import Settings

ROOT = Path(__file__).parents[1]
FOLDER = ROOT / "custom_components" / "period_compare"


def load(name: str) -> dict[str, Any]:
    """Return a JSON file of the integration."""
    return json.loads((FOLDER / name).read_text(encoding="utf-8"))


def keys(content: Any, path: str = "") -> set[str]:
    """Return the paths of all texts."""
    if not isinstance(content, dict):
        return {path}
    return {
        found
        for key, value in content.items()
        for found in keys(value, f"{path}.{key}")
    }


def test_same_keys() -> None:
    """Test that no language misses a text."""
    assert keys(load("translations/en.json")) == keys(load("translations/de.json"))


def test_files_are_up_to_date() -> None:
    """Test that the script was run after the last change."""
    script = ROOT / "scripts" / "update_translations.py"
    result = subprocess.run(
        [sys.executable, str(script), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout


def test_every_sensor_has_a_name_and_an_icon() -> None:
    """Test all sensors which the options can create."""
    options = {
        "periods": list(Period),
        "comparisons": list(Basis),
        "outputs": list(Output),
        "extras": list(Extra),
        "forecast": True,
        "price": {"mode": "fixed", "fixed": 1},
        "targets": dict.fromkeys(Period, 1),
    }
    names = load("translations/en.json")["entity"]["sensor"]
    icons = load("icons.json")["entity"]["sensor"]
    for kind in Kind:
        for plan in Settings.from_options(options, kind).sensors():
            assert plan.key in names
            assert plan.key in icons


def test_every_option_has_a_text() -> None:
    """Test the options of all selectors."""
    selectors = load("translations/en.json")["selector"]
    for key, enum in {
        "period": Period,
        "comparison": Basis,
        "output": Output,
        "extra": Extra,
        "price_mode": PriceMode,
        "kind": Kind,
    }.items():
        assert set(selectors[key]["options"]) == set(enum)
