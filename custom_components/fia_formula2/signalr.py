"""Minimal client for the classic ASP.NET SignalR 2.x protocol used by FIA."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlencode, urlsplit, urlunsplit

import aiohttp

from .const import (
    DATA_FEEDS,
    HUB_NAME,
    JOIN_FEEDS,
    LIVE_TIMING_PAGE,
    SERIES,
    SIGNALR_CLIENT_PROTOCOL,
)

_LOGGER = logging.getLogger(__name__)
MessageCallback = Callable[[dict[str, Any]], Awaitable[None]]
StateCallback = Callable[[bool, str | None], Awaitable[None]]


class SignalRConnectionError(Exception):
    """Raised when the FIA SignalR connection cannot be established."""


def _websocket_url(base_url: str) -> str:
    parts = urlsplit(base_url)
    scheme = "wss" if parts.scheme == "https" else "ws"
    return urlunsplit((scheme, parts.netloc, parts.path.rstrip("/") + "/connect", "", ""))


class FIAClassicSignalRClient:
    """Connect to FIA's ASP.NET SignalR 2.x hub using its legacy wire format."""

    def __init__(self, session: aiohttp.ClientSession, hub_url: str) -> None:
        self._session = session
        self._hub_url = hub_url.rstrip("/")
        self._connection_data = json.dumps([{"name": HUB_NAME}], separators=(",", ":"))
        self._headers = {
            "Origin": "https://www.fiaformula2.com",
            "Referer": LIVE_TIMING_PAGE,
        }
        self._invocation_id = 0

    def _query(self, **extra: str) -> dict[str, str]:
        return {
            "clientProtocol": SIGNALR_CLIENT_PROTOCOL,
            "connectionData": self._connection_data,
            **extra,
        }

    async def _negotiate(self) -> str:
        """Request a classic SignalR connection token."""
        url = f"{self._hub_url}/negotiate"
        try:
            async with self._session.get(
                url,
                params=self._query(),
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as response:
                response.raise_for_status()
                payload = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise SignalRConnectionError(f"SignalR negotiate failed: {err}") from err

        token = payload.get("ConnectionToken") or payload.get("connectionToken")
        if not token:
            raise SignalRConnectionError("FIA negotiate response did not include a connection token")
        return str(token)

    async def _start(self, token: str) -> None:
        """Complete the classic SignalR /start handshake."""
        params = self._query(
            transport="webSockets",
            connectionToken=token,
        )
        try:
            async with self._session.get(
                f"{self._hub_url}/start",
                params=params,
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as response:
                response.raise_for_status()
                payload = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise SignalRConnectionError(f"SignalR start failed: {err}") from err

        if payload.get("Response", "started").lower() != "started":
            raise SignalRConnectionError(f"Unexpected SignalR start response: {payload}")

    async def _invoke(self, websocket: aiohttp.ClientWebSocketResponse, method: str, args: list[Any]) -> None:
        """Send a classic SignalR hub invocation (not the ASP.NET Core protocol)."""
        self._invocation_id += 1
        await websocket.send_json(
            {
                "H": HUB_NAME,
                "M": method,
                "A": args,
                "I": self._invocation_id,
            },
            dumps=lambda value: json.dumps(value, separators=(",", ":")),
        )

    async def async_listen(
        self,
        on_message: MessageCallback,
        on_state: StateCallback,
    ) -> None:
        """Connect, subscribe to the required feeds, and process until disconnected."""
        token = await self._negotiate()
        params = self._query(
            transport="webSockets",
            connectionToken=token,
            tid="0",
        )
        ws_url = f"{_websocket_url(self._hub_url)}?{urlencode(params)}"

        try:
            async with self._session.ws_connect(
                ws_url,
                headers=self._headers,
                heartbeat=20,
                receive_timeout=60,
                timeout=25,
                autoclose=True,
                autoping=True,
            ) as websocket:
                await self._start(token)
                self._invocation_id = 0
                await self._invoke(websocket, "JoinFeeds", [SERIES, JOIN_FEEDS])
                await self._invoke(websocket, "GetData2", [SERIES, DATA_FEEDS, 1])
                await on_state(True, None)
                _LOGGER.debug("Connected to FIA Formula 2 SignalR hub")

                async for packet in websocket:
                    if packet.type == aiohttp.WSMsgType.TEXT:
                        await self._process_text(packet.data, on_message)
                    elif packet.type == aiohttp.WSMsgType.BINARY:
                        try:
                            await self._process_text(packet.data.decode("utf-8"), on_message)
                        except UnicodeDecodeError:
                            _LOGGER.debug("Ignoring non-UTF8 FIA SignalR frame")
                    elif packet.type in (
                        aiohttp.WSMsgType.CLOSED,
                        aiohttp.WSMsgType.CLOSE,
                        aiohttp.WSMsgType.ERROR,
                    ):
                        break
        except asyncio.CancelledError:
            raise
        except (aiohttp.ClientError, TimeoutError, OSError) as err:
            raise SignalRConnectionError(f"FIA WebSocket disconnected: {err}") from err
        finally:
            await on_state(False, None)

    async def _process_text(self, raw: str, on_message: MessageCallback) -> None:
        """Parse the JSON persistentResponse envelope used by SignalR 2.x."""
        if not raw or raw.strip() in ("{}", "null"):
            return
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            _LOGGER.debug("Ignoring malformed FIA SignalR frame")
            return
        if not isinstance(payload, dict):
            return
        if payload.get("E"):
            _LOGGER.warning("FIA SignalR hub reported an error: %s", payload.get("E"))
            return
        await on_message(payload)

