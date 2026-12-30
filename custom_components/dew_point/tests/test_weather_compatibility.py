"""Regression coverage for weather attributes and repair diagnostics."""

from enum import StrEnum
import runpy
from types import SimpleNamespace

from homeassistant.components import weather
from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.schema_config_entry_flow import SchemaFlowError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dew_point import DOMAIN, config_flow, diagnostics, repairs
from custom_components.dew_point.const import (
    CONF_SOURCE_TYPE,
    CONF_WEATHER_ENTITY,
    SOURCE_TYPE_WEATHER,
)
from custom_components.dew_point.preview import DewPointPreview
from custom_components.dew_point.runtime import DewPointRuntime

SOURCE = "weather.test_garden"


@pytest.mark.parametrize("legacy", ["both", "capability", "neither"])
def test_weather_keys(monkeypatch, legacy):
    """Cover both, one or no exported weather enums without loading old Core."""
    from custom_components.dew_point import compat

    class State(StrEnum):
        TEMPERATURE = "temperature"
        HUMIDITY = "humidity"

    class Capability(StrEnum):
        TEMPERATURE_UNIT = "temperature_unit"

    monkeypatch.setattr(weather, "WeatherEntityStateAttribute", State, raising=False)
    monkeypatch.setattr(
        weather, "WeatherEntityCapabilityAttribute", Capability, raising=False
    )
    if legacy == "both":
        monkeypatch.delattr(weather, "WeatherEntityStateAttribute")
    if legacy != "neither":
        monkeypatch.delattr(weather, "WeatherEntityCapabilityAttribute")
    module = runpy.run_path(compat.__file__)
    state = module["WeatherEntityStateAttribute"]
    capability = module["WeatherEntityCapabilityAttribute"]
    if legacy != "both":
        assert state is State
    if legacy == "neither":
        assert capability is Capability
    assert state.HUMIDITY == "humidity"
    assert state.TEMPERATURE == "temperature"
    assert capability.TEMPERATURE_UNIT == "temperature_unit"


@pytest.mark.parametrize(("value", "unit"), [(20, "°C"), (68, "°F")])
async def test_weather_source_validation_repairs_and_recovery(hass, value, unit):
    """Use the same native weather attributes throughout a helper's life."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Private garden",
        options={CONF_SOURCE_TYPE: SOURCE_TYPE_WEATHER, CONF_WEATHER_ENTITY: SOURCE},
    )
    entry.add_to_hass(hass)
    handler = SimpleNamespace(parent_handler=SimpleNamespace(hass=hass))
    attrs = {"temperature": value, "temperature_unit": unit, "humidity": 50}
    hass.states.async_set(SOURCE, "sunny", attrs)
    assert config_flow._validate_weather_source(handler, SOURCE) == SOURCE
    assert repairs._replacement_error(hass, CONF_WEATHER_ENTITY, SOURCE) is None
    runtime = DewPointRuntime(hass, entry)
    runtime.async_start()
    snapshots = []
    preview = DewPointPreview(
        hass, entry.options, lambda state, attrs: snapshots.append((state, attrs))
    )
    stop_preview = preview.async_start()
    try:
        assert runtime.data.available
        assert runtime.data.properties.air_temperature_c == pytest.approx(20)
        assert float(snapshots[-1][0]) == pytest.approx(
            runtime.data.properties.dew_point_c
        )
        assert snapshots[-1][1]["temperature"] == pytest.approx(20)
        assert snapshots[-1][1]["humidity"] == 50
        assert runtime.data.humidity_percent == 50
        assert runtime.data.temperature_native_unit == unit
        hass.states.async_set(SOURCE, "sunny", {**attrs, "humidity": None})
        await hass.async_block_till_done()
        assert not runtime.data.available
        assert snapshots[-1][0] == "unavailable"
        with pytest.raises(SchemaFlowError):
            config_flow._validate_weather_source(handler, SOURCE)
        assert (
            repairs._replacement_error(hass, CONF_WEATHER_ENTITY, SOURCE)
            == "replacement_incompatible"
        )
        registry = ir.async_get(hass)
        issue_id = repairs.source_issue_id(
            entry.entry_id, CONF_WEATHER_ENTITY, repairs.SourceIssueType.INCOMPATIBLE
        )
        issue = registry.async_get_issue(DOMAIN, issue_id)
        assert issue and issue.is_persistent
        keys = diagnostics.ISSUE_KEYS_TO_REDACT
        assert async_redact_data(issue.translation_placeholders, keys) == {
            "entity_id": REDACTED,
            "helper_name": REDACTED,
        }
        assert async_redact_data(issue.data, keys) == {
            "entry_id": REDACTED,
            "source_key": CONF_WEATHER_ENTITY,
            "issue_type": "incompatible",
        }
        assert issue.translation_placeholders == {
            "entity_id": SOURCE,
            "helper_name": entry.title,
        }
        assert issue.data["entry_id"] == entry.entry_id
        hass.states.async_set(SOURCE, "sunny", attrs)
        await hass.async_block_till_done()
        assert runtime.data.available
        assert snapshots[-1] == snapshots[0]
        assert registry.async_get_issue(DOMAIN, issue_id) is None
    finally:
        stop_preview()
        runtime.async_stop()
