"""Test preconditioning firmware asset selection."""

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant

from custom_components.wican_eb.github_releases import (
    GitHubReleasesCoordinator,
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


async def _refresh_with_releases(
    hass: HomeAssistant, stream: str, releases: list[dict],
) -> GitHubReleasesCoordinator:
    coordinator = GitHubReleasesCoordinator(hass, stream=stream)
    with patch(
        "custom_components.wican_eb.github_releases.async_get_clientsession",
    ) as mock_session:
        response = AsyncMock()
        response.json = AsyncMock(return_value=releases)
        response.raise_for_status = MagicMock()
        mock_session.return_value.get = AsyncMock(return_value=response)
        await coordinator.async_refresh()
    return coordinator


async def test_coordinator_picks_matching_build(hass: HomeAssistant) -> None:
    """The newest release with the device's build is offered."""
    releases = [
        {
            "tag_name": "v2.0.3",
            "draft": True,
            "assets": [{"name": "wican-fw_eb-fd_v2.0.3.bin"}],
        },
        {
            "tag_name": "v2.0.2",
            "draft": False,
            "assets": [{"name": "wican-fw_obd_v2.0.2.bin"}],
        },
        {
            "tag_name": "v2.0.1",
            "draft": False,
            "prerelease": True,
            "assets": [
                {"name": "wican-fw_eb-fd_v2.0.1.bin"},
                {"name": "wican-fw_obd_v2.0.1.bin"},
            ],
        },
    ]
    eb_fd = await _refresh_with_releases(hass, STREAM_EB_FD, releases)
    assert eb_fd.data["tag_name"] == "v2.0.1"
    obd = await _refresh_with_releases(hass, STREAM_OBD, releases)
    assert obd.data["tag_name"] == "v2.0.2"


async def test_coordinator_ignores_unknown_stream_and_legacy_assets(
    hass: HomeAssistant,
) -> None:
    """Legacy custom assets and unknown hardware get no release."""
    releases = [
        {
            "tag_name": "v2.0.0",
            "draft": False,
            "assets": [{"name": "wican-fw_custom_v2.0.0.bin"}],
        },
    ]
    eb_fd = await _refresh_with_releases(hass, STREAM_EB_FD, releases)
    assert eb_fd.data == {}
    unknown = await _refresh_with_releases(hass, STREAM_UNKNOWN, releases)
    assert unknown.data == {}
