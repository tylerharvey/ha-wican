"""Remote climate commands on preconditioning firmware.

The device replays its own head-unit sequences on
``POST /precondition_climate_start?c=...&t=...&o=...`` with the
remote-command PIN in ``X-Remote-Pin``. What is held here: the command and
option encoding, the PIN never going out without being configured, the
device's refusals, the status keys kept by the poll, and the buttons that
appear on a device that reports remote-command support.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from homeassistant.const import CONF_WEBHOOK_ID, Platform
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
import voluptuous as vol
from yarl import URL

from custom_components.wican_eb.config_flow import _valid_remote_pin
from custom_components.wican_eb.const import (
    CONF_POST_INTERVAL,
    CONF_REMOTE_PIN,
    DOMAIN,
    REMOTE_COMMAND_CHARGE_START,
    REMOTE_COMMAND_CHARGE_STOP,
    REMOTE_COMMAND_LOCK,
    REMOTE_COMMAND_START,
    REMOTE_COMMAND_STOP,
    REMOTE_COMMAND_UNLOCK,
    REMOTE_SETPOINT_DEFAULT_C,
    SERVICE_REMOTE_CHARGE_START,
    SERVICE_REMOTE_CHARGE_STOP,
    SERVICE_REMOTE_CLIMATE_START,
    SERVICE_REMOTE_CLIMATE_STOP,
    SERVICE_REMOTE_LOCK,
    SERVICE_REMOTE_UNLOCK,
    STATUS_POLL_ALLOWED_KEYS,
)
from custom_components.wican_eb.coordinator import MeatPiDataUpdateCoordinator
from custom_components.wican_eb.remote_climate import (
    climate_options_mask,
    climate_seat_query,
    remote_command_params,
)
from tests.device_sim import MeatPiDeviceSimulator

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

PIN = "246810"
BASE = "http://192.168.1.101"


@pytest.fixture
def mock_capability_probe() -> None:
    """Keep the stub probe: a legacy preconditioning device has no V6 API."""
    return


def _device_id(hass: HomeAssistant, entry_id: str) -> str:
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry_id)
    assert devices
    return devices[0].id


async def _device(
    hass: HomeAssistant,
    hass_client: Any,
    aioclient_mock: Any,
    *,
    pin: str | None = PIN,
) -> MeatPiDeviceSimulator:
    sim = MeatPiDeviceSimulator.from_preset(hass, hass_client, "wican_legacy")
    options = {} if pin is None else {CONF_REMOTE_PIN: pin}
    await sim.async_setup(options=options)
    return sim


def _mock_command(
    aioclient_mock: Any,
    sim: MeatPiDeviceSimulator,
    *,
    status: int = 200,
    text: str = "ok",
) -> None:
    """Answer the remote command route on every address the device has."""
    for base in sim.entry.runtime_data.coordinator.device_base_urls():
        aioclient_mock.post(
            f"{base}/precondition_climate_start",
            status=status,
            text=text,
        )


def _last_request(aioclient_mock: Any) -> tuple[str, str, dict[str, Any]]:
    method, url, _data, headers = aioclient_mock.mock_calls[-1]
    return method, str(url), headers


def test_command_params_and_options() -> None:
    """The start names its setpoint in tenths and its option bits."""
    assert remote_command_params(REMOTE_COMMAND_START) == {
        "c": "0",
        "t": "22.0",
    }
    assert remote_command_params(
        REMOTE_COMMAND_START,
        temperature=22.5,
        options=climate_options_mask(
            ["front_defrost", "steering_wheel_heat"],
        ),
    ) == {"c": "0", "t": "22.5", "o": "5"}
    assert (
        climate_options_mask(
            ["front_defrost", "rear_defrost", "steering_wheel_heat"],
        )
        == 7
    )
    for command in (
        REMOTE_COMMAND_STOP,
        REMOTE_COMMAND_LOCK,
        REMOTE_COMMAND_UNLOCK,
        REMOTE_COMMAND_CHARGE_START,
        REMOTE_COMMAND_CHARGE_STOP,
    ):
        assert remote_command_params(
            command, temperature=99, options=0xFFFF,
        ) == {"c": str(command)}
    with pytest.raises(ValueError, match="Temperature must be between"):
        remote_command_params(REMOTE_COMMAND_START, temperature=33)
    with pytest.raises(ValueError, match="Unknown remote climate option bits"):
        remote_command_params(REMOTE_COMMAND_START, options=0x08)
    with pytest.raises(ValueError, match="Unknown remote climate option bits"):
        remote_command_params(REMOTE_COMMAND_START, options=-1)
    with pytest.raises(ValueError, match="Unknown remote climate option"):
        climate_options_mask(["sunroof"])


def test_seat_query_encoding() -> None:
    """The four seat levels follow driver, passenger, rear_left, rear_right."""
    assert climate_seat_query(None) is None
    assert climate_seat_query({}) is None
    assert climate_seat_query({"driver": "no_change"}) is None
    assert climate_seat_query(
        {"driver": "low_heat", "passenger": "high_heat"},
    ) == "6,8,0,0"
    assert climate_seat_query(
        {
            "driver": "medium_heat",
            "passenger": "off",
            "rear_left": "low_heat",
            "rear_right": "high_heat",
        },
    ) == "7,2,6,8"
    assert remote_command_params(
        REMOTE_COMMAND_START, seats="6,8,0,0",
    ) == {"c": "0", "t": "22.0", "s": "6,8,0,0"}
    for command in (
        REMOTE_COMMAND_STOP,
        REMOTE_COMMAND_LOCK,
        REMOTE_COMMAND_UNLOCK,
        REMOTE_COMMAND_CHARGE_START,
        REMOTE_COMMAND_CHARGE_STOP,
    ):
        with pytest.raises(ValueError, match="Seat levels are only valid for a start"):
            remote_command_params(command, seats="6,8,0,0")
        assert remote_command_params(command) == {"c": str(command)}
    with pytest.raises(ValueError, match="Rear seats do not support medium heat"):
        climate_seat_query({"rear_left": "medium_heat"})
    with pytest.raises(ValueError, match="Unknown remote seat level"):
        climate_seat_query({"driver": "medium_vent"})
    with pytest.raises(ValueError, match="Unknown remote climate seat"):
        climate_seat_query({"middle": "off"})


async def test_start_sends_setpoint_options_and_pin(
    hass: HomeAssistant,
    hass_client: Any,
    aioclient_mock: Any,
) -> None:
    """The action carries c/t/o in the query and the PIN in the header."""
    sim = await _device(hass, hass_client, aioclient_mock)
    answer = "Remote command requested: start at 22.5 C, front defrost"
    _mock_command(aioclient_mock, sim, text=answer)

    response = await hass.services.async_call(
        DOMAIN,
        SERVICE_REMOTE_CLIMATE_START,
        {
            "device_id": _device_id(hass, sim.entry.entry_id),
            "temperature": 22.5,
            "options": ["front_defrost"],
        },
        blocking=True,
        return_response=True,
    )

    assert response == {"message": answer}
    method, url, headers = _last_request(aioclient_mock)
    assert method == "POST"
    parsed = URL(url)
    assert parsed.path == "/precondition_climate_start"
    assert dict(parsed.query) == {"c": "0", "t": "22.5", "o": "1"}
    assert headers["X-Remote-Pin"] == PIN


async def test_every_command_index_and_the_defaults(
    hass: HomeAssistant,
    hass_client: Any,
    aioclient_mock: Any,
) -> None:
    """Stop, lock and unlock send only their index; start defaults to 22 C."""
    sim = await _device(hass, hass_client, aioclient_mock)
    _mock_command(aioclient_mock, sim)
    device_id = _device_id(hass, sim.entry.entry_id)

    expected = (
        (SERVICE_REMOTE_CLIMATE_START, {"c": "0", "t": "22.0"}),
        (SERVICE_REMOTE_CLIMATE_STOP, {"c": "1"}),
        (SERVICE_REMOTE_LOCK, {"c": "2"}),
        (SERVICE_REMOTE_UNLOCK, {"c": "3"}),
        (SERVICE_REMOTE_CHARGE_START, {"c": "4"}),
        (SERVICE_REMOTE_CHARGE_STOP, {"c": "5"}),
    )
    for service, query in expected:
        await hass.services.async_call(
            DOMAIN,
            service,
            {"device_id": device_id},
            blocking=True,
            return_response=True,
        )
        assert dict(URL(_last_request(aioclient_mock)[1]).query) == query
    assert remote_command_params(REMOTE_COMMAND_START)["t"] == str(
        REMOTE_SETPOINT_DEFAULT_C,
    )


async def test_missing_pin_sends_nothing(
    hass: HomeAssistant,
    hass_client: Any,
    aioclient_mock: Any,
) -> None:
    """Without a configured PIN the device is not asked at all."""
    sim = await _device(hass, hass_client, aioclient_mock, pin=None)
    _mock_command(aioclient_mock, sim)

    with pytest.raises(HomeAssistantError) as caught:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_REMOTE_LOCK,
            {"device_id": _device_id(hass, sim.entry.entry_id)},
            blocking=True,
        )

    assert caught.value.translation_key == "remote_pin_not_configured"
    assert not [call for call in aioclient_mock.mock_calls if "/precondition_climate_start" in str(call[1])]


@pytest.mark.parametrize(
    ("status", "text", "key"),
    [
        (401, "Incorrect PIN", "remote_pin_incorrect"),
        (401, "Remote command PIN required", "remote_pin_required"),
        (
            409,
            "Set a remote-command PIN in Settings before continuing",
            "remote_pin_not_set_on_device",
        ),
        (
            409,
            ("Climate start/stop need Independent Bus Mode (Settings: CAN Connection Mode)"),
            "remote_bus_mode",
        ),
        (
            409,
            "Remote command already running or a CAN bus is disabled",
            "remote_command_failed",
        ),
        (400, "Invalid seat selection", "remote_seat_selection"),
        (429, "Too many attempts; try again in 42 s", "remote_command_locked_out"),
    ],
)
async def test_device_refusals_become_errors(  # noqa: PLR0917
    hass: HomeAssistant,
    hass_client: Any,
    aioclient_mock: Any,
    status: int,
    text: str,
    key: str,
) -> None:
    """A refused PIN, a default PIN and a wrong bus mode each say so."""
    sim = await _device(hass, hass_client, aioclient_mock)
    device_id = _device_id(hass, sim.entry.entry_id)
    _mock_command(aioclient_mock, sim, status=status, text=text)
    with pytest.raises(HomeAssistantError) as caught:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_REMOTE_CLIMATE_START,
            {"device_id": device_id},
            blocking=True,
        )
    assert caught.value.translation_key == key


async def test_admin_auth_401_starts_reauthentication(
    hass: HomeAssistant,
    hass_client: Any,
    aioclient_mock: Any,
) -> None:
    """A 401 that is not about the remote PIN asks for the admin password."""
    sim = await _device(hass, hass_client, aioclient_mock)
    device_id = _device_id(hass, sim.entry.entry_id)
    _mock_command(aioclient_mock, sim, status=401, text="Unauthorized")

    with pytest.raises(HomeAssistantError) as caught:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_REMOTE_LOCK,
            {"device_id": device_id},
            blocking=True,
        )
    await hass.async_block_till_done()

    assert caught.value.translation_key == "device_auth_required"
    assert sim.entry.runtime_data.auth_required


async def test_oversized_200_answer_is_success(
    hass: HomeAssistant,
    hass_client: Any,
    aioclient_mock: Any,
) -> None:
    """An oversized answer is still a queued command, with a generic message."""
    sim = await _device(hass, hass_client, aioclient_mock)
    device_id = _device_id(hass, sim.entry.entry_id)
    _mock_command(aioclient_mock, sim, text="x" * 5000)

    response = await hass.services.async_call(
        DOMAIN,
        SERVICE_REMOTE_LOCK,
        {"device_id": device_id},
        blocking=True,
        return_response=True,
    )

    assert response == {"message": "Remote command requested"}


async def test_remote_status_keys_reach_the_coordinator() -> None:
    """The poll keeps the remote-command state and drops unknown secrets."""
    for key in (
        "remote_climate_active",
        "climate_ican_heartbeat",
        "remote_climate_status",
        "pin_configured",
        "remote_charge_active",
        "climate_state_valid",
        "climate_on",
        "climate_fan_valid",
        "climate_fan_level",
        "climate_setpoint_valid",
        "climate_setpoint_c",
        "climate_auto_valid",
        "climate_auto_on",
        "driver_seat_valid",
        "driver_seat_level",
    ):
        assert key in STATUS_POLL_ALLOWED_KEYS


async def test_buttons_and_sensors_appear_with_remote_status(
    hass: HomeAssistant,
    hass_client: Any,
    aioclient_mock: Any,
) -> None:
    """A device reporting remote_climate_active gets the four command buttons."""
    sim = await _device(hass, hass_client, aioclient_mock)
    coordinator = sim.entry.runtime_data.coordinator
    status = {
        "remote_climate_active": True,
        "climate_ican_heartbeat": True,
        "remote_climate_status": "Remote command: start at 22.0 C",
        "pin_configured": True,
        "remote_climate_active_extra": True,
    }
    with patch.object(
        MeatPiDataUpdateCoordinator,
        "_async_fetch_status",
        return_value=status,
    ):
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    assert coordinator.data["status"]["remote_climate_status"] == ("Remote command: start at 22.0 C")
    for key in (
        "start_climate",
        "stop_climate",
        "lock_doors",
        "unlock_doors",
    ):
        assert hass.states.get(f"button.wican_obd_sim_{key}") is not None
    assert (
        hass.states.get(
            "binary_sensor.wican_obd_sim_remote_climate_active",
        ).state
        == "on"
    )
    assert (
        hass.states.get(
            "sensor.wican_obd_sim_remote_climate_status",
        ).state
        == "Remote command: start at 22.0 C"
    )


async def test_new_remote_commands_and_status_entities(
    hass: HomeAssistant,
    hass_client: Any,
    aioclient_mock: Any,
) -> None:
    """Charge buttons, seat selectors and cabin/charge status appear together."""
    sim = await _device(hass, hass_client, aioclient_mock)
    coordinator = sim.entry.runtime_data.coordinator
    status = {
        "remote_climate_active": False,
        "remote_charge_active": True,
        "climate_state_valid": True,
        "climate_on": True,
        "climate_fan_valid": True,
        "climate_fan_level": 7,
        "climate_setpoint_valid": True,
        "climate_setpoint_c": 21.5,
        "climate_auto_valid": True,
        "climate_auto_on": True,
        "steering_wheel_heat_valid": True,
        "steering_wheel_heat_on": True,
        "trunk_valid": True,
        "trunk_open": False,
        "hood_open": False,
        "charge_port_valid": True,
        "charge_port_open": True,
        "plugged_in": True,
        "driver_seat_valid": True,
        "driver_seat_level": "low heat",
        "driver_seat_raw": 6,
        "driver_seat_age_ms": 10,
    }
    with patch.object(
        MeatPiDataUpdateCoordinator,
        "_async_fetch_status",
        return_value=status,
    ):
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    assert hass.states.get("button.wican_obd_sim_start_charging") is not None
    assert hass.states.get("button.wican_obd_sim_stop_charging") is not None
    assert (
        hass.states.get("binary_sensor.wican_obd_sim_remote_charging_active").state
        == "on"
    )
    assert hass.states.get("sensor.wican_obd_sim_cabin_fan_level").state == "7"
    assert hass.states.get("sensor.wican_obd_sim_cabin_setpoint").state == "21.5"
    assert hass.states.get("sensor.wican_obd_sim_driver_seat_climate").state == "low heat"
    assert hass.states.get("binary_sensor.wican_obd_sim_cabin_climate_on").state == "on"
    assert hass.states.get("binary_sensor.wican_obd_sim_plugged_in").state == "on"
    plugged_in = hass.states.get("binary_sensor.wican_obd_sim_plugged_in")
    assert plugged_in.attributes["charge_port_valid"] is True
    assert hass.states.get("binary_sensor.wican_obd_sim_charge_port_open") is None

    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        Platform.SELECT,
        DOMAIN,
        f"{sim.entry.entry_id}_remote_seat_driver",
    )
    assert entity_id is not None
    assert hass.states.get(entity_id).state == "no_change"
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": entity_id, "option": "medium_heat"},
        blocking=True,
    )
    assert hass.states.get(entity_id).state == "medium_heat"

    _mock_command(aioclient_mock, sim, text="ok")
    await hass.services.async_call(
        DOMAIN,
        SERVICE_REMOTE_CLIMATE_START,
        {"device_id": _device_id(hass, sim.entry.entry_id)},
        blocking=True,
        return_response=True,
    )
    assert dict(URL(_last_request(aioclient_mock)[1]).query) == {
        "c": "0", "t": "22.0", "s": "7,0,0,0",
    }

    await hass.services.async_call(
        DOMAIN,
        SERVICE_REMOTE_CLIMATE_START,
        {
            "device_id": _device_id(hass, sim.entry.entry_id),
            "seat_levels": {"driver": "no_change"},
        },
        blocking=True,
        return_response=True,
    )
    assert dict(URL(_last_request(aioclient_mock)[1]).query) == {
        "c": "0", "t": "22.0",
    }

    await hass.services.async_call(
        DOMAIN,
        SERVICE_REMOTE_CLIMATE_START,
        {
            "device_id": _device_id(hass, sim.entry.entry_id),
            "seat_levels": {"driver": "high_heat", "rear_right": "off"},
        },
        blocking=True,
        return_response=True,
    )
    assert dict(URL(_last_request(aioclient_mock)[1]).query) == {
        "c": "0", "t": "22.0", "s": "8,0,0,2",
    }


async def test_start_button_uses_the_default_setpoint_and_seat_levels(
    hass: HomeAssistant,
    hass_client: Any,
    aioclient_mock: Any,
) -> None:
    """The button sends the start with 22 C, no options and the stored seats."""
    sim = await _device(hass, hass_client, aioclient_mock)
    _mock_command(aioclient_mock, sim)
    coordinator = sim.entry.runtime_data.coordinator
    with patch.object(
        MeatPiDataUpdateCoordinator,
        "_async_fetch_status",
        return_value={"remote_climate_active": False},
    ):
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    entity_id = er.async_get(hass).async_get_entity_id(
        Platform.SELECT,
        DOMAIN,
        f"{sim.entry.entry_id}_remote_seat_driver",
    )
    assert entity_id is not None
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": entity_id, "option": "medium_heat"},
        blocking=True,
    )

    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.wican_obd_sim_start_climate"},
        blocking=True,
    )

    query = dict(URL(_last_request(aioclient_mock)[1]).query)
    assert query == {"c": "0", "t": "22.0", "s": "7,0,0,0"}


def test_remote_pin_rules_match_the_device() -> None:
    """The device takes 6-32 printable characters; blank keeps the PIN."""
    assert _valid_remote_pin("") == ""
    assert _valid_remote_pin("123456") == "123456"
    assert _valid_remote_pin("x" * 32) == "x" * 32
    for bad in ("12345", "x" * 33, "123 456", "123\x7f456"):
        with pytest.raises(vol.Invalid):
            _valid_remote_pin(bad)


async def test_blank_remote_pin_keeps_the_stored_one(
    hass: HomeAssistant,
) -> None:
    """A blank field does not erase the PIN when other options change."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_WEBHOOK_ID: "test_webhook", "mdns": "http://wican.local"},
        options={CONF_POST_INTERVAL: 15, CONF_REMOTE_PIN: PIN},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={CONF_POST_INTERVAL: 30, CONF_REMOTE_PIN: ""},
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_REMOTE_PIN] == PIN
    assert result["data"][CONF_POST_INTERVAL] == 30

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={CONF_POST_INTERVAL: 30, CONF_REMOTE_PIN: "654321"},
    )
    assert result["data"][CONF_REMOTE_PIN] == "654321"
