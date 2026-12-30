"""Use weather attribute enums when available, retaining older Core keys."""

from enum import StrEnum

# Core introduced the state and capability enums in different releases.
try:
    from homeassistant.components.weather import WeatherEntityStateAttribute
except ImportError:

    class WeatherEntityStateAttribute(StrEnum):
        HUMIDITY = "humidity"
        TEMPERATURE = "temperature"


try:
    from homeassistant.components.weather import WeatherEntityCapabilityAttribute
except ImportError:

    class WeatherEntityCapabilityAttribute(StrEnum):
        TEMPERATURE_UNIT = "temperature_unit"
