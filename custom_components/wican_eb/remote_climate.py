"""Remote climate commands on preconditioning firmware.

The firmware replays its own head-unit sequence through
``POST /precondition_climate_start``. The command index, setpoint and option
bitmask travel in the query, and the remote-command PIN in the
``X-Remote-Pin`` header. The setpoint is only meaningful for a start; the
other commands ignore it. A queued command answers 200 with a sentence,
while refusals carry the device's own reason in the body.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from aiohttp import ClientError, ServerFingerprintMismatch
from homeassistant.const import Platform
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from yarl import URL

from .const import (
    CONF_REMOTE_PIN,
    DOMAIN,
    REMOTE_CLIMATE_OPTION_BITS,
    REMOTE_CLIMATE_OPTION_MASK,
    REMOTE_COMMAND_LABELS,
    REMOTE_COMMAND_PATH,
    REMOTE_COMMAND_START,
    REMOTE_COMMAND_TIMEOUT,
    REMOTE_SEAT_KEYS,
    REMOTE_SEAT_LEVELS,
    REMOTE_SEAT_NO_CHANGE,
    REMOTE_SETPOINT_DEFAULT_C,
    REMOTE_SETPOINT_MAX_C,
    REMOTE_SETPOINT_MIN_C,
)
from .device_tls import device_request
from .exceptions import MeatPiApiAuthError, MeatPiApiCertificateError
from .helpers import (
    api_command_error,
    async_read_capped,
    device_auth_headers,
)

if TYPE_CHECKING:
    from collections.abc import Iterable

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from . import MeatPiConfigEntry

_ANSWER_MAX_BYTES = 2048
_OVERSIZED_ANSWER = "Remote command requested"


def climate_options_mask(options: Iterable[str] | None) -> int:
    """Turn the named climate options into the firmware's bitmask."""
    mask = 0
    for option in options or ():
        try:
            mask |= REMOTE_CLIMATE_OPTION_BITS[option]
        except KeyError as err:
            raise ValueError(f"Unknown remote climate option: {option}") from err
    return mask


def climate_seat_query(seats: dict[str, str] | None) -> str | None:
    """Encode the four named seat levels into the firmware's s= value."""
    if not seats:
        return None
    keys = REMOTE_SEAT_KEYS
    unknown = set(seats) - set(keys)
    if unknown:
        raise ValueError(f"Unknown remote climate seat: {', '.join(sorted(unknown))}")
    values = [seats.get(key, REMOTE_SEAT_NO_CHANGE) for key in keys]
    bad = [value for value in values if value not in REMOTE_SEAT_LEVELS]
    if bad:
        raise ValueError(f"Unknown remote seat level: {', '.join(bad)}")
    levels = [REMOTE_SEAT_LEVELS[value] for value in values]
    rear = levels[2:]
    if REMOTE_SEAT_LEVELS["medium_heat"] in rear:
        raise ValueError("Rear seats do not support medium heat")
    if all(level == 0 for level in levels):
        return None
    return ",".join(str(level) for level in levels)


def requested_seat_levels(
    hass: HomeAssistant,
    entry: MeatPiConfigEntry,
    overrides: dict[str, str] | None = None,
) -> dict[str, str]:
    """Read the stored seat level selectors for the device."""
    registry = er.async_get(hass)
    seats: dict[str, str] = {}
    for key in REMOTE_SEAT_KEYS:
        entity_id = registry.async_get_entity_id(
            Platform.SELECT,
            DOMAIN,
            f"{entry.entry_id}_remote_seat_{key}",
        )
        if entity_id is not None:
            state = hass.states.get(entity_id)
            if state is not None and state.state in REMOTE_SEAT_LEVELS:
                seats[key] = state.state
    if overrides:
        seats.update(overrides)
    return seats


def start_seat_query(
    hass: HomeAssistant,
    entry: MeatPiConfigEntry,
    overrides: dict[str, str] | None = None,
) -> str | None:
    """The s= query value for a climate start."""
    return climate_seat_query(requested_seat_levels(hass, entry, overrides))


def remote_command_params(
    command: int,
    *,
    temperature: float = REMOTE_SETPOINT_DEFAULT_C,
    options: int = 0,
    seats: str | None = None,
) -> dict[str, str]:
    """The query parameters of one remote command."""
    if command not in REMOTE_COMMAND_LABELS:
        raise ValueError(f"Unknown remote command: {command}")
    params = {"c": str(command)}
    if command == REMOTE_COMMAND_START:
        if not REMOTE_SETPOINT_MIN_C <= temperature <= REMOTE_SETPOINT_MAX_C:
            raise ValueError(
                f"Temperature must be between {REMOTE_SETPOINT_MIN_C} and {REMOTE_SETPOINT_MAX_C} C",
            )
        if (
            isinstance(options, bool)
            or not isinstance(options, int)
            or options < 0
            or options & ~REMOTE_CLIMATE_OPTION_MASK
        ):
            raise ValueError(f"Unknown remote climate option bits: {options}")
        tenths = round(temperature * 10)
        params["t"] = f"{tenths // 10}.{tenths % 10}"
        if options:
            params["o"] = str(options)
        if seats is not None:
            params["s"] = seats
    elif seats is not None:
        raise ValueError("Seat levels are only valid for a start command")
    return params


def _device_error(
    hass: HomeAssistant, entry: ConfigEntry[Any], status: int, body: str,
) -> HomeAssistantError:
    """The error for an answer the device gave a remote command."""
    message = body.strip()
    lowered = message.lower()
    if status == 401:
        if "pin" in lowered:
            key = (
                "remote_pin_required"
                if "required" in lowered
                else "remote_pin_incorrect"
            )
            return HomeAssistantError(translation_domain=DOMAIN, translation_key=key)
        return api_command_error(
            hass,
            entry,
            MeatPiApiAuthError(message or "HTTP 401"),
        )
    if status in (400, 409) and "invalid seat selection" in lowered:
        return HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="remote_seat_selection",
        )
    if status == 409:
        if "set a remote-command pin" in lowered:
            error = HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="remote_pin_not_set_on_device",
            )
        elif "independent bus mode" in lowered:
            error = HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="remote_bus_mode",
            )
        else:
            error = None
        if error is not None:
            return error
    if status == 429:
        return HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="remote_command_locked_out",
            translation_placeholders={"error": message},
        )
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="remote_command_failed",
        translation_placeholders={"error": message or f"HTTP {status}"},
    )


async def async_request_remote_command(
    hass: HomeAssistant,
    entry: ConfigEntry[Any],
    command: int,
    *,
    temperature: float = REMOTE_SETPOINT_DEFAULT_C,
    options: int = 0,
    seats: str | None = None,
) -> str:
    """Send one remote command to the device and return its answer."""
    pin = entry.options.get(CONF_REMOTE_PIN)
    if not isinstance(pin, str) or not pin:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="remote_pin_not_configured",
        )

    params = remote_command_params(
        command,
        temperature=temperature,
        options=options,
        seats=seats,
    )
    session = async_get_clientsession(hass)
    coordinator = entry.runtime_data.coordinator
    saw_not_found = False
    last_error: Exception | None = None
    for base in coordinator.device_base_urls():
        try:
            url = URL(base).with_path(REMOTE_COMMAND_PATH).with_query(params)
        except ValueError:
            continue
        address, tls = device_request(entry, url)
        headers = {
            **device_auth_headers(entry),
            "X-Remote-Pin": pin,
        }
        try:
            async with asyncio.timeout(REMOTE_COMMAND_TIMEOUT):
                async with session.post(
                    address,
                    headers=headers,
                    allow_redirects=False,
                    **tls,
                ) as response:
                    raw = await async_read_capped(response, _ANSWER_MAX_BYTES)
                    body = (
                        raw.decode("utf-8", errors="replace")
                        if raw is not None
                        else ""
                    )
                    status = response.status
        except ServerFingerprintMismatch as err:
            raise api_command_error(
                hass,
                entry,
                MeatPiApiCertificateError(
                    "Remote command: the device shows another certificate",
                    got=err.got.hex(),
                ),
            ) from err
        except (TimeoutError, ClientError) as err:
            # Another address of the same device may still answer.
            last_error = err
            continue

        if status == 200:
            return body if raw is not None else _OVERSIZED_ANSWER
        if status == 404:
            saw_not_found = True
            continue
        raise _device_error(hass, entry, status, body)

    if saw_not_found:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="remote_command_unsupported",
        )
    raise HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="remote_command_unreachable",
        translation_placeholders={
            "error": str(last_error) if last_error is not None else "no address",
        },
    )
