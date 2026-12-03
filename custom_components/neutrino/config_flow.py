"""Dialogs to add a box and to change how it is reached and shown."""

from __future__ import annotations

import ipaddress
import logging
import re
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    DeviceInfo,
    NeutrinoAuthError,
    NeutrinoConnectionError,
    NeutrinoError,
    NeutrinoResponseError,
)
from .const import (
    CONF_BOUQUETS,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_USERNAME,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import NeutrinoConfigEntry, create_client, device_data

_LOGGER = logging.getLogger(__name__)

_HOST_NAME = re.compile(r"[0-9A-Za-z_]([0-9A-Za-z_.-]*[0-9A-Za-z_])?\.?")


def _split_address(text: str, port: int) -> tuple[str, int] | None:
    """Take an address apart the way people type it.

    Besides a bare host name or IP address, a link copied from the browser
    ("http://box:8080/") and "host:port" are understood; a port given that
    way wins over `port`. Returns None for what cannot be an address.
    """
    host = text.strip()
    if "://" in host:
        host = host.split("://", 1)[1]
    host = host.split("/", 1)[0].rpartition("@")[2]
    number: str | None = None
    if host.startswith("["):
        host, _, rest = host[1:].partition("]")
        if rest:
            if not rest.startswith(":"):
                return None
            number = rest[1:]
    elif host.count(":") == 1:
        host, _, number = host.partition(":")
    if number is not None:
        if not (number.isascii() and number.isdigit()):
            return None
        if not 0 < int(number) < 65536:
            return None
        port = int(number)
    if ":" in host:
        try:
            ipaddress.IPv6Address(host.partition("%")[0])
        except ValueError:
            return None
    elif not _HOST_NAME.fullmatch(host):
        return None
    return host, port


def _address_schema(host: str | None = None, port: int = DEFAULT_PORT) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=host or vol.UNDEFINED): cv.string,
            vol.Required(CONF_PORT, default=port): cv.port,
        }
    )


def _login_schema(username: str = DEFAULT_USERNAME) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_USERNAME, default=username): cv.string,
            vol.Required(CONF_PASSWORD): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
        }
    )


class NeutrinoConfigFlow(ConfigFlow, domain=DOMAIN):
    """Adds a box, renews its login, or moves it to another address."""

    VERSION = 1

    def __init__(self) -> None:
        self._address: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: NeutrinoConfigEntry,
    ) -> NeutrinoOptionsFlow:
        return NeutrinoOptionsFlow()

    async def _async_probe(
        self, data: Mapping[str, Any], errors: dict[str, str]
    ) -> DeviceInfo | None:
        """Ask the box at an address who it is.

        Returns None and names the problem in `errors` if that fails.
        NeutrinoAuthError is left to the caller.
        """
        client = create_client(self.hass, data)
        try:
            info = await client.async_get_device_info()
            await client.async_get_state()
        except NeutrinoAuthError:
            raise
        except NeutrinoConnectionError:
            errors["base"] = "cannot_connect"
        except NeutrinoResponseError:
            errors["base"] = "not_neutrino"
        except NeutrinoError:
            _LOGGER.exception("Unexpected answer from %s", client.base_url)
            errors["base"] = "unknown"
        else:
            return info
        return None

    async def _async_abort_if_another_box(
        self, entry: NeutrinoConfigEntry, info: DeviceInfo
    ) -> None:
        """Abort unless the box that answered is the one of the entry."""
        if not entry.unique_id:
            return
        if not info.mac:
            raise AbortFlow("another_device")
        await self.async_set_unique_id(format_mac(info.mac), raise_on_progress=False)
        self._abort_if_unique_id_mismatch(reason="another_device")

    async def _async_create(
        self, data: dict[str, Any], info: DeviceInfo
    ) -> ConfigFlowResult:
        address = {CONF_HOST: data[CONF_HOST], CONF_PORT: data[CONF_PORT]}
        if info.mac:
            await self.async_set_unique_id(format_mac(info.mac))
            self._abort_if_unique_id_configured(updates=address)
        else:
            self._async_abort_entries_match(address)
        return self.async_create_entry(
            title=info.name, data={**data, **device_data(info)}
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the address of the box."""
        errors: dict[str, str] = {}
        if user_input is not None:
            address = _split_address(user_input[CONF_HOST], user_input[CONF_PORT])
            if address is None:
                errors["base"] = "invalid_host"
            else:
                self._address = {CONF_HOST: address[0], CONF_PORT: address[1]}
                try:
                    info = await self._async_probe(self._address, errors)
                except NeutrinoAuthError:
                    return await self.async_step_auth()
                if info is not None:
                    return await self._async_create(self._address, info)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                _address_schema(), user_input
            ),
            errors=errors,
        )

    async def async_step_auth(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the login of a box that wants one."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**self._address, **user_input}
            try:
                info = await self._async_probe(data, errors)
            except NeutrinoAuthError:
                errors["base"] = "invalid_auth"
            else:
                if info is not None:
                    return await self._async_create(data, info)
        return self.async_show_form(
            step_id="auth",
            data_schema=_login_schema(),
            errors=errors,
            description_placeholders={"host": self._address[CONF_HOST]},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start over with the login after the box refused it."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the login the box accepts now."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                info = await self._async_probe({**entry.data, **user_input}, errors)
            except NeutrinoAuthError:
                errors["base"] = "invalid_auth"
            else:
                if info is not None:
                    await self._async_abort_if_another_box(entry, info)
                    return self.async_update_reload_and_abort(
                        entry, data_updates=user_input
                    )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=_login_schema(
                entry.data.get(CONF_USERNAME) or DEFAULT_USERNAME
            ),
            errors=errors,
            description_placeholders={"name": entry.title},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the new address of a box."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            address = _split_address(user_input[CONF_HOST], user_input[CONF_PORT])
            if address is None:
                errors["base"] = "invalid_host"
            else:
                moved = {CONF_HOST: address[0], CONF_PORT: address[1]}
                try:
                    info = await self._async_probe({**entry.data, **moved}, errors)
                except NeutrinoAuthError:
                    errors["base"] = "invalid_auth"
                else:
                    if info is not None:
                        await self._async_abort_if_another_box(entry, info)
                        return self.async_update_reload_and_abort(
                            entry, data_updates={**moved, **device_data(info)}
                        )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                _address_schema(entry.data[CONF_HOST], entry.data[CONF_PORT]),
                user_input,
            ),
            errors=errors,
            description_placeholders={"name": entry.title},
        )


class NeutrinoOptionsFlow(OptionsFlowWithReload):
    """Settings of a box that is already added."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask how often to poll and which bouquets fill the source list."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        selected: list[str] = list(options.get(CONF_BOUQUETS, []))
        names = list(selected)
        try:
            client = create_client(self.hass, self.config_entry.data)
            bouquets = await client.async_get_bouquets()
        except NeutrinoError:
            # The box is off: offer what is selected, so it can be kept.
            pass
        else:
            names = list(dict.fromkeys(bouquet.name for bouquet in bouquets))
            names += [name for name in selected if name not in names]

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): vol.All(
                    NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_SCAN_INTERVAL,
                            max=MAX_SCAN_INTERVAL,
                            step=1,
                            unit_of_measurement="s",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Coerce(int),
                ),
                vol.Optional(CONF_BOUQUETS, default=selected): SelectSelector(
                    SelectSelectorConfig(
                        options=names,
                        multiple=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
