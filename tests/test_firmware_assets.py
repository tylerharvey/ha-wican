"""Test preconditioning firmware asset selection."""

from custom_components.wican_eb.github_releases import (
    STREAM_EB_FD,
    STREAM_OBD,
    STREAM_UNKNOWN,
    firmware_asset_for_hardware,
    firmware_asset_stream,
)


def test_firmware_asset_stream_matches_only_current_builds() -> None:
    """Only the EB-FD and OBD preconditioning assets are installable."""
    assert firmware_asset_stream(
        {"name": "wican-fw_eb-fd_v420_eb-100-rc2.bin"},
    ) == STREAM_EB_FD
    assert firmware_asset_stream(
        {"name": "wican-fw_obd_v420_eb-100-rc2.bin"},
    ) == STREAM_OBD
    for name in (
        "wican-fw_custom_v420_eb-013-beta.bin",
        "wican-fw_obd_pro_v445p.bin",
        "wican-fw_usb_v413u.bin",
        "wican-fw_eb-fd_v420.bin.zip",
        "notes.txt",
    ):
        assert firmware_asset_stream({"name": name}) == STREAM_UNKNOWN


def test_firmware_asset_for_hardware_picks_matching_asset() -> None:
    """Hardware maps to its own asset and unknown hardware gets none."""
    assets = [
        {"name": "wican-fw_obd_v420_eb-100-rc2.bin"},
        {"name": "wican-fw_eb-fd_v420_eb-100-rc2.bin"},
    ]
    assert firmware_asset_for_hardware(
        assets, "WiCAN-EB-FD",
    )["name"] == "wican-fw_eb-fd_v420_eb-100-rc2.bin"
    assert firmware_asset_for_hardware(
        assets, "WiCAN-OBD",
    )["name"] == "wican-fw_obd_v420_eb-100-rc2.bin"
    assert firmware_asset_for_hardware(assets, "WiCAN-PROTO") is None
    assert firmware_asset_for_hardware(
        [{"name": "wican-fw_custom_v420_eb-013-beta.bin"}],
        "WiCAN-EB-FD",
    ) is None
