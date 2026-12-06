"""Config flow for FIA Formula 2 Live Timing."""

from __future__ import annotations

from urllib.parse import urlsplit

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_URL
from homeassistant.data_entry_flow import FlowResult

from .const import DEFAULT_HUB_URL, DOMAIN


class FIAFormula2ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for FIA Formula 2."""

    VERSION = 1

    async def async_step_user(self, user_input: dict | None = None) -> FlowResult:
        """Configure the FIA SignalR hub endpoint."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].strip().rstrip("/")
            parsed_url = urlsplit(url)
            if parsed_url.scheme not in ("https", "http") or not parsed_url.netloc or parsed_url.username or parsed_url.password:
                errors[CONF_URL] = "invalid_url"
            else:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="FIA Formula 2 Live Timing",
                    data={CONF_URL: url},
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_URL, default=DEFAULT_HUB_URL): str,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
            description_placeholders={"default_url": DEFAULT_HUB_URL},
        )
