from dataclasses import dataclass, field
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntityDescription,
)
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfTime


@dataclass(frozen=True, kw_only=True)
class MeatPiBinarySensorEntityDescription(BinarySensorEntityDescription):
    extra_attributes: list[str] | None = field(default_factory=list)
    requires_obd: bool = False
    """Only create this entity on device types that poll a vehicle
    (profile.supports_obd_pids); a GPS/LTE product has no ECU."""

@dataclass(frozen=True, kw_only=True)
class MeatPiSensorEntityDescription(SensorEntityDescription):
    extra_attributes: list[str] | None = field(default_factory=list)

SENSOR_DESCRIPTIONS: tuple[MeatPiSensorEntityDescription, ...] = (
    MeatPiSensorEntityDescription(
        # The car's 12V battery: a primary reading alongside HV state of
        # charge and temperature, not device health, so not diagnostic.
        key="batt_voltage",
        translation_key="batt_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        # A measurement since 2.0.0-beta2: the catch-up imports the hours the
        # device logged for it (firmware 6.0.0-beta.15), and Home Assistant
        # asks for a repair of a sensor that has statistics and no state class.
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="V",
        suggested_display_precision=1,
        extra_attributes=[
            "batt_alert",
            "batt_alert_volt",
            "batt_alert_protocol",
            "batt_alert_topic",
            "batt_alert_time",
        ],
    ),
    # Preconditioning firmware (Kia/Hyundai E-GMP) status keys, read from the
    # car's CAN traffic rather than OBD PIDs. Stock firmware never sends them,
    # so these entities stay unknown on a stock device.
    MeatPiSensorEntityDescription(
        key="battery_soc_pct",
        translation_key="battery_soc_pct",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="%",
        suggested_display_precision=1,
        extra_attributes=[
            "battery_soc_valid",
            "battery_soc_age_ms",
        ],
    ),
    MeatPiSensorEntityDescription(
        key="battery_temp_min_c",
        translation_key="battery_temp_min_c",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="°C",
        suggested_display_precision=0,
        extra_attributes=[
            "battery_temp_valid",
            "battery_temp_age_ms",
        ],
    ),
    MeatPiSensorEntityDescription(
        key="battery_temp_max_c",
        translation_key="battery_temp_max_c",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="°C",
        suggested_display_precision=0,
        extra_attributes=[
            "battery_temp_valid",
            "battery_temp_age_ms",
        ],
    ),
    MeatPiSensorEntityDescription(
        # Which E-GMP car the firmware identified from CAN traffic this session.
        key="egmp_car_model_detected",
        translation_key="egmp_car_model_detected",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.ENUM,
        options=["ev6", "ioniq5", "ioniq6"],
    ),
    MeatPiSensorEntityDescription(
        # The device's own sentence about a remote command it is running or
        # has just finished (queued, replay steps, refusal).
        key="remote_climate_status",
        translation_key="remote_climate_status",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    MeatPiSensorEntityDescription(
        # Cabin state decoded from the DATC broadcasts by preconditioning
        # firmware: climate_on, fan level, auto mode and setpoint.
        key="climate_fan_level",
        translation_key="climate_fan_level",
        extra_attributes=["climate_fan_valid"],
    ),
    MeatPiSensorEntityDescription(
        key="climate_setpoint_c",
        translation_key="climate_setpoint_c",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="°C",
        suggested_display_precision=1,
        extra_attributes=["climate_setpoint_valid"],
    ),
    MeatPiSensorEntityDescription(
        # Seat heater/ventilation level reported by the four seat frames.
        key="driver_seat_level",
        translation_key="driver_seat_level",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "off",
            "low heat",
            "medium heat",
            "high heat",
            "low vent",
            "medium vent",
            "high vent",
            "unknown",
        ],
        extra_attributes=["driver_seat_valid", "driver_seat_raw", "driver_seat_age_ms"],
    ),
    MeatPiSensorEntityDescription(
        key="passenger_seat_level",
        translation_key="passenger_seat_level",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "off",
            "low heat",
            "medium heat",
            "high heat",
            "low vent",
            "medium vent",
            "high vent",
            "unknown",
        ],
        extra_attributes=[
            "passenger_seat_valid", "passenger_seat_raw", "passenger_seat_age_ms",
        ],
    ),
    MeatPiSensorEntityDescription(
        key="rear_left_seat_level",
        translation_key="rear_left_seat_level",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "off",
            "low heat",
            "medium heat",
            "high heat",
            "low vent",
            "medium vent",
            "high vent",
            "unknown",
        ],
        extra_attributes=[
            "rear_left_seat_valid", "rear_left_seat_raw", "rear_left_seat_age_ms",
        ],
    ),
    MeatPiSensorEntityDescription(
        key="rear_right_seat_level",
        translation_key="rear_right_seat_level",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "off",
            "low heat",
            "medium heat",
            "high heat",
            "low vent",
            "medium vent",
            "high vent",
            "unknown",
        ],
        extra_attributes=[
            "rear_right_seat_valid", "rear_right_seat_raw", "rear_right_seat_age_ms",
        ],
    ),
    MeatPiSensorEntityDescription(
        key="wifi_mode",
        translation_key="wifi_mode",
        entity_category=EntityCategory.DIAGNOSTIC,
        extra_attributes=[
            "ap_ch",
            "ap_auto_disable",
            "sta_status",
            "mdns",
        ],
    ),
    MeatPiSensorEntityDescription(
        key="vpn_status",
        translation_key="vpn_status",
        entity_category=EntityCategory.DIAGNOSTIC,
        extra_attributes=[
            "vpn_ip",
        ],
    ),
    MeatPiSensorEntityDescription(
        key="uptime",
        translation_key="uptime",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)

BINARY_SENSOR_DESCRIPTIONS: tuple[MeatPiBinarySensorEntityDescription, ...] = (
    MeatPiBinarySensorEntityDescription(
        # On only for "Ready", from the car's power state frame on CAN. Newer
        # firmware names the other power states instead of saying "Not Ready".
        key="can_ready_state",
        translation_key="can_ready_state",
        device_class=BinarySensorDeviceClass.RUNNING,
        requires_obd=True,
    ),
    MeatPiBinarySensorEntityDescription(
        key="precondition_requested",
        translation_key="precondition_requested",
        requires_obd=True,
    ),
    MeatPiBinarySensorEntityDescription(
        key="precondition_active",
        translation_key="precondition_active",
        device_class=BinarySensorDeviceClass.RUNNING,
        requires_obd=True,
        extra_attributes=["precondition_starting"],
    ),
    MeatPiBinarySensorEntityDescription(
        # A remote command is queued or replaying on the device.
        key="remote_climate_active",
        translation_key="remote_climate_active",
        device_class=BinarySensorDeviceClass.RUNNING,
        requires_obd=True,
    ),
    MeatPiBinarySensorEntityDescription(
        # A remote charge start is holding the charging session open.
        key="remote_charge_active",
        translation_key="remote_charge_active",
        device_class=BinarySensorDeviceClass.RUNNING,
        requires_obd=True,
    ),
    MeatPiBinarySensorEntityDescription(
        # Cabin climate on/off from the DATC broadcasts.
        key="climate_on",
        translation_key="climate_on",
        requires_obd=True,
        extra_attributes=["climate_state_valid"],
    ),
    MeatPiBinarySensorEntityDescription(
        # Automatic blower mode running (0x42A DATC_MltAutoBlrTxt).
        key="climate_auto_on",
        translation_key="climate_auto_on",
        requires_obd=True,
        extra_attributes=["climate_auto_valid"],
    ),
    MeatPiBinarySensorEntityDescription(
        key="steering_wheel_heat_on",
        translation_key="steering_wheel_heat_on",
        requires_obd=True,
        extra_attributes=["steering_wheel_heat_valid"],
    ),
    MeatPiBinarySensorEntityDescription(
        key="trunk_open",
        translation_key="trunk_open",
        device_class=BinarySensorDeviceClass.OPENING,
        requires_obd=True,
        extra_attributes=["trunk_valid"],
    ),
    MeatPiBinarySensorEntityDescription(
        key="hood_open",
        translation_key="hood_open",
        device_class=BinarySensorDeviceClass.OPENING,
        requires_obd=True,
    ),
    MeatPiBinarySensorEntityDescription(
        key="plugged_in",
        translation_key="plugged_in",
        requires_obd=True,
        extra_attributes=["charge_port_valid"],
    ),
    MeatPiBinarySensorEntityDescription(
        # The device heard the car's I-CAN heartbeat: climate start/stop need
        # it, and the requirement is independent bus mode.
        key="climate_ican_heartbeat",
        translation_key="climate_ican_heartbeat",
        entity_category=EntityCategory.DIAGNOSTIC,
        requires_obd=True,
    ),
    MeatPiBinarySensorEntityDescription(
        key="pin_configured",
        translation_key="pin_configured",
        entity_category=EntityCategory.DIAGNOSTIC,
        requires_obd=True,
    ),
    MeatPiBinarySensorEntityDescription(
        key="ecu_status",
        translation_key="ecu_status",
        requires_obd=True,
        extra_attributes=[
            "obd_chip_status",
        ],
    ),
    MeatPiBinarySensorEntityDescription(
        key="ble_status",
        translation_key="ble_status",
        entity_category=EntityCategory.DIAGNOSTIC,
        extra_attributes=[
            "ble_power",
        ],
    ),
)

def get_sensor_attributes(entity_description: Any, data: dict[str, Any]) -> dict[str, Any]:
    status = data.get("status", {}) if isinstance(data, dict) else {}
    if not isinstance(status, dict):
        return {}
    attrs = {}
    for attr_key in getattr(entity_description, "extra_attributes", None) or []:
        if status.get(attr_key) is not None:
            attrs[attr_key] = status[attr_key]
    return attrs
