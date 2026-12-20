"""GitHub Releases coordinator for WiCAN firmware updates."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import re
import time
from typing import TYPE_CHECKING, Any, cast

import aiohttp
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DOMAIN,
    GITHUB_API_RELEASES_URL,
    GITHUB_API_TIMEOUT,
    GITHUB_OWNER,
    GITHUB_RELEASES_UPDATE_INTERVAL,
    GITHUB_REPO,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(seconds=GITHUB_RELEASES_UPDATE_INTERVAL)

_SHARED_FETCH_KEY = f"{DOMAIN}_releases_shared_fetch"

# Preconditioning firmware ships the EB-FD (esp32s3) and OBD (esp32c3)
# builds as assets of the same release.
STREAM_OBD = "obd"
STREAM_EB_FD = "eb-fd"
STREAM_UNKNOWN = ""


def hardware_stream(hw_version: Any) -> str:
    """Map the preconditioning firmware's hardware version to its build."""
    hw = re.sub(r"[^a-z0-9]+", "-", str(hw_version or "").lower()).strip("-")
    if hw in {STREAM_EB_FD, "wican-eb-fd"} or hw.startswith("wican-eb-fd-"):
        return STREAM_EB_FD
    if hw in {STREAM_OBD, "wican-obd"} or hw.startswith("wican-obd-"):
        return STREAM_OBD
    return STREAM_UNKNOWN


def firmware_asset_stream(asset: Any) -> str:
    """The build an asset belongs to, or unknown for stock/legacy assets."""
    if not isinstance(asset, dict):
        return STREAM_UNKNOWN
    name = str(asset.get("name") or "").strip().lower()
    if not name.startswith("wican-fw_") or not name.endswith(".bin"):
        return STREAM_UNKNOWN
    tokens = name.removeprefix("wican-fw_").removesuffix(".bin").split("_")
    if not tokens:
        return STREAM_UNKNOWN
    if any(token in {"pro", "usb", "custom"} for token in tokens[1:]):
        return STREAM_UNKNOWN
    if tokens[0] in {STREAM_EB_FD, STREAM_OBD}:
        return tokens[0]
    return STREAM_UNKNOWN


def firmware_asset_for_hardware(
    assets: Any, hw_version: Any,
) -> dict[str, Any] | None:
    """Pick the current release asset for a device's hardware version."""
    stream = hardware_stream(hw_version)
    if not stream or not isinstance(assets, list):
        return None
    for asset in assets:
        if firmware_asset_stream(asset) == stream:
            return cast("dict[str, Any]", asset)
    return None


def release_matches_stream(release: dict[str, Any], stream: str) -> bool:
    """True when the release carries an asset for the device's build."""
    if not stream:
        return False
    assets = release.get("assets")
    if not isinstance(assets, list):
        return False
    return any(firmware_asset_stream(asset) == stream for asset in assets)


class GitHubReleasesCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator to fetch GitHub releases."""

    def __init__(self, hass: HomeAssistant, stream: str = STREAM_UNKNOWN) -> None:
        """Initialize the coordinator.

        Args:
            hass: Home Assistant instance.
            stream: The device's firmware build ("eb-fd", "obd", or unknown).

        """
        super().__init__(
            hass,
            _LOGGER,
            name="MeatPi firmware releases",
            update_interval=UPDATE_INTERVAL,
        )
        self._stream = stream

    def set_stream(self, stream: str) -> bool:
        """Switch firmware stream; returns True when it changed.

        A manually added entry has no hw_version until the device's first
        push — the caller re-derives the stream when it learns it and
        requests a refresh so the right release is offered without a
        reload.
        """
        if stream == self._stream:
            return False
        self._stream = stream
        return True

    async def _async_update_data(self) -> dict[str, Any]:
        """Return the latest installable release for this device's stream."""
        releases = await _get_shared_fetch(self.hass).async_get(self.hass)

        # Preconditioning builds ship as prereleases, so they are not
        # filtered by prerelease flag. Releases come back newest-first.
        candidates = [
            r
            for r in releases
            if isinstance(r, dict)
            and not r.get("draft")
            and release_matches_stream(r, self._stream)
        ]
        if not candidates:
            _LOGGER.warning(
                "No releases with firmware for stream %s", self._stream or "unknown",
            )
            return {}

        latest = candidates[0]
        _LOGGER.debug("Latest release: %s", latest.get("tag_name"))
        return latest


async def _async_fetch_releases(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Fetch the raw release list from GitHub. Raises UpdateFailed."""
    url = GITHUB_API_RELEASES_URL.format(owner=GITHUB_OWNER, repo=GITHUB_REPO)
    session = async_get_clientsession(hass)
    try:
        async with asyncio.timeout(GITHUB_API_TIMEOUT):
            response = await session.get(
                url,
                headers={"Accept": "application/vnd.github.v3+json"},
            )
            response.raise_for_status()
            releases = await response.json()
    except TimeoutError as err:
        raise UpdateFailed("Timeout fetching GitHub releases") from err
    except aiohttp.ClientError as err:
        raise UpdateFailed(f"Error fetching GitHub releases: {err}") from err
    except (ValueError, KeyError) as err:
        raise UpdateFailed(f"Invalid response from GitHub: {err}") from err

    # A proxy or captive portal can return 200 with a non-list body;
    # treat any unexpected shape as a failed update.
    if not isinstance(releases, list):
        raise UpdateFailed(
            f"Unexpected GitHub response shape: {type(releases).__name__}",
        )
    return cast("list[dict[str, Any]]", releases)


class _SharedReleasesFetch:
    """One GitHub fetch serving every config entry.

    Each entry's coordinator polls hourly; without sharing, N devices
    multiply against GitHub's 60/hour unauthenticated per-IP limit
    (which the params and catalog fetches also consume). The first
    coordinator to poll after expiry refreshes the cache; the rest are
    served from it. Failures are not cached, so a coordinator retries
    the real fetch on its next poll.
    """

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._releases: list[dict[str, Any]] | None = None
        self._fetched_at = 0.0

    async def async_get(self, hass: HomeAssistant) -> list[dict[str, Any]]:
        async with self._lock:
            now = time.monotonic()
            if (
                self._releases is not None
                and now - self._fetched_at < GITHUB_RELEASES_UPDATE_INTERVAL
            ):
                return self._releases
            releases = await _async_fetch_releases(hass)
            self._releases = releases
            self._fetched_at = time.monotonic()
            return releases


def _get_shared_fetch(hass: HomeAssistant) -> _SharedReleasesFetch:
    shared = hass.data.get(_SHARED_FETCH_KEY)
    if shared is None:
        shared = hass.data[_SHARED_FETCH_KEY] = _SharedReleasesFetch()
    return cast("_SharedReleasesFetch", shared)
