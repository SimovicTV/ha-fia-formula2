"""Push coordinator and reconnect loop for FIA live timing."""

from __future__ import annotations

import asyncio
import logging
import time
from copy import deepcopy

from aiohttp import ClientSession
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import DOMAIN
from .feed_parser import apply_hub_message, fresh_state
from .signalr import FIAClassicSignalRClient

_LOGGER = logging.getLogger(__name__)


class F2Coordinator(DataUpdateCoordinator[dict]):
    """Maintain the last known F2 feed data and publish push updates."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=None)
        self.hass = hass
        self.entry = entry
        self.hub_url = entry.data[CONF_URL]
        self._state = fresh_state()
        self._session: ClientSession = async_get_clientsession(hass)
        self._client = FIAClassicSignalRClient(self._session, self.hub_url)
        self._connection_task: asyncio.Task | None = None
        self._clock_task: asyncio.Task | None = None
        self._stopping = False
        self._retry_delay = 5

    async def _async_update_data(self) -> dict:
        """Return the latest push state if a refresh is requested manually."""
        return self._snapshot()

    def _snapshot(self) -> dict:
        snapshot = deepcopy(self._state)
        # The transient lap lookup cache contains only numeric IDs, position and lap count.
        # Do not include it in coordinator data exposed to entities.
        snapshot.pop("_lap_lines", None)
        snapshot.pop("_leader_id", None)
        # Flatten Weather values for SensorEntity native_value lookup.
        snapshot.update(snapshot.get("weather", {}))
        snapshot["remaining_seconds"] = self.remaining_seconds
        snapshot["remaining_time"] = self.remaining_time
        return snapshot

    @property
    def remaining_seconds(self) -> int | None:
        """Return the live countdown, extrapolating while FIA says it is running."""
        seconds = self._state.get("remaining_seconds")
        if seconds is None:
            return None
        received = self._state.get("remaining_received_monotonic")
        if self._state.get("clock_running") is True and received is not None:
            seconds -= int(max(0, time.monotonic() - received))
        return max(0, int(seconds))

    @property
    def remaining_time(self) -> str | None:
        """Format the countdown as HH:MM:SS."""
        seconds = self.remaining_seconds
        if seconds is None:
            return None
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    async def async_start(self) -> None:
        """Start the SignalR reconnect loop and local countdown refresh loop."""
        self._stopping = False
        self.async_set_updated_data(self._snapshot())
        self._connection_task = self.hass.async_create_task(self._connection_loop())
        self._clock_task = self.hass.async_create_task(self._clock_loop())

    async def async_stop(self) -> None:
        """Stop background tasks cleanly."""
        self._stopping = True
        for task in (self._connection_task, self._clock_task):
            if task:
                task.cancel()
        for task in (self._connection_task, self._clock_task):
            if task:
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        self._connection_task = None
        self._clock_task = None

    async def _connection_loop(self) -> None:
        """Reconnect with bounded exponential backoff."""
        while not self._stopping:
            try:
                await self._client.async_listen(self._handle_message, self._handle_connection_state)
                if not self._stopping:
                    raise ConnectionError("FIA SignalR connection ended")
            except asyncio.CancelledError:
                raise
            except Exception as err:  # Keep the integration loaded during provider outages.
                _LOGGER.warning("FIA Formula 2 connection unavailable: %s", err)
                self._state["last_error"] = str(err)
                self._state["connected"] = False
                self.async_set_updated_data(self._snapshot())
            if not self._stopping:
                await asyncio.sleep(self._retry_delay)
                self._retry_delay = min(self._retry_delay * 2, 300)

    async def _handle_connection_state(self, connected: bool, error: str | None) -> None:
        """Publish connection state changes."""
        self._state["connected"] = connected
        self._state["last_error"] = error
        if connected:
            self._retry_delay = 5
            self._state["last_error"] = None
        self.async_set_updated_data(self._snapshot())

    async def _handle_message(self, message: dict) -> None:
        """Apply one SignalR envelope and notify entities when useful data changed."""
        changed = apply_hub_message(self._state, message, time.monotonic())
        if changed:
            self._state["last_error"] = None
            self.async_set_updated_data(self._snapshot())

    async def _clock_loop(self) -> None:
        """Refresh the displayed countdown once per second while it is running."""
        while not self._stopping:
            await asyncio.sleep(1)
            if self._state.get("clock_running") is True and self._state.get("remaining_seconds") is not None:
                self.async_set_updated_data(self._snapshot())
