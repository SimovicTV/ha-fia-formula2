"""Sensor entities for FIA Formula 2 Live Timing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, NAME
from .coordinator import F2Coordinator


@dataclass(frozen=True, kw_only=True)
class F2SensorDescription(SensorEntityDescription):
    """Describe a Formula 2 sensor."""


SENSORS: tuple[F2SensorDescription, ...] = (
    F2SensorDescription(key="session_name", name="Session", icon="mdi:flag-checkered"),
    F2SensorDescription(key="session_status", name="Session Status", icon="mdi:traffic-light"),
    F2SensorDescription(key="track_status", name="Track Status", icon="mdi:flag"),
    F2SensorDescription(key="remaining_time", name="Remaining Time", icon="mdi:timer-outline"),
    F2SensorDescription(key="current_lap", name="Current Lap", icon="mdi:counter"),
    F2SensorDescription(key="race_name", name="Race", icon="mdi:trophy-outline"),
    F2SensorDescription(key="circuit", name="Circuit", icon="mdi:road-variant"),
    F2SensorDescription(key="round", name="Round", icon="mdi:numeric"),
    F2SensorDescription(key="season", name="Season", icon="mdi:calendar-range"),
    F2SensorDescription(key="country", name="Country", icon="mdi:earth"),
    F2SensorDescription(key="date", name="Session Date", icon="mdi:calendar"),
    F2SensorDescription(
        key="air_temperature", name="Air Temperature", native_unit_of_measurement="°C",
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1, icon="mdi:thermometer",
    ),
    F2SensorDescription(
        key="track_temperature", name="Track Temperature", native_unit_of_measurement="°C",
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1, icon="mdi:thermometer-lines",
    ),
    F2SensorDescription(
        key="humidity", name="Humidity", native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1, icon="mdi:water-percent",
    ),
    F2SensorDescription(
        key="pressure", name="Pressure", native_unit_of_measurement="hPa",
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1, icon="mdi:gauge",
    ),
    F2SensorDescription(
        key="wind_speed", name="Wind Speed", native_unit_of_measurement="m/s",
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1, icon="mdi:weather-windy",
    ),
    F2SensorDescription(
        key="wind_direction", name="Wind Direction", native_unit_of_measurement="°",
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=0, icon="mdi:compass-rose",
    ),
    F2SensorDescription(
        key="rainfall", name="Rainfall", icon="mdi:weather-rainy",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up FIA Formula 2 sensors."""
    coordinator: F2Coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(F2Sensor(coordinator, entry, description) for description in SENSORS)


class F2Sensor(CoordinatorEntity[F2Coordinator], SensorEntity):
    """A single value supplied by FIA's live timing feeds."""

    entity_description: F2SensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: F2Coordinator,
        entry: ConfigEntry,
        description: F2SensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{DOMAIN}_{description.key}"
        self.entity_id = f"sensor.f2_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, DOMAIN)},
            name=NAME,
            manufacturer="Fédération Internationale de l'Automobile",
            model="Formula 2 Live Timing",
            configuration_url="https://www.fiaformula2.com/livetiming/index.html",
        )

    @property
    def available(self) -> bool:
        """Only mark data available while the live feed is connected and known."""
        return bool(self.coordinator.data.get("connected")) and self.coordinator.data.get(self.entity_description.key) is not None

    @property
    def native_value(self) -> Any:
        """Return the latest feed value."""
        key = self.entity_description.key
        if key == "remaining_time":
            return self.coordinator.remaining_time
        return self.coordinator.data.get(key)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose only source metadata relevant to the selected sensor."""
        key = self.entity_description.key
        data = self.coordinator.data
        if key == "track_status":
            return {
                "status_code": data.get("track_status_code"),
                "timestamp": data.get("track_timestamp"),
            }
        if key == "session_status":
            return {"timestamp": data.get("session_timestamp")}
        if key == "remaining_time":
            return {
                "remaining_seconds": self.coordinator.remaining_seconds,
                "clock_running": data.get("clock_running"),
                "timestamp": data.get("remaining_timestamp"),
            }
        if key == "current_lap":
            return {
                "leader_completed_laps": data.get("current_lap"),
                "value_semantics": "laps completed by the timing feed's P1 line",
            }
        if key in data.get("weather", {}):
            return {"timestamp": data.get("weather_timestamps", {}).get(key)}
        return None
