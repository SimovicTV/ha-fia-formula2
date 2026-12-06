"""Binary sensor entities for FIA Formula 2 Live Timing."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity, BinarySensorEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, NAME
from .coordinator import F2Coordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the FIA session clock binary sensor."""
    coordinator: F2Coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([F2ClockRunningSensor(coordinator, entry)])


class F2ClockRunningSensor(CoordinatorEntity[F2Coordinator], BinarySensorEntity):
    """Whether the FIA session countdown is actively running."""

    entity_description = BinarySensorEntityDescription(
        key="clock_running",
        name="Clock Running",
        icon="mdi:timer-play-outline",
    )
    _attr_has_entity_name = True

    def __init__(self, coordinator: F2Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_clock_running"
        self.entity_id = "binary_sensor.f2_clock_running"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, DOMAIN)},
            name=NAME,
            manufacturer="Fédération Internationale de l'Automobile",
            model="Formula 2 Live Timing",
            configuration_url="https://www.fiaformula2.com/livetiming/index.html",
        )

    @property
    def available(self) -> bool:
        """Clock state is available after a timefeed has been received."""
        return bool(self.coordinator.data.get("connected")) and self.coordinator.data.get("clock_running") is not None

    @property
    def is_on(self) -> bool | None:
        """Return FIA's freerun boolean without reinterpretation."""
        value = self.coordinator.data.get("clock_running")
        return value if isinstance(value, bool) else None
