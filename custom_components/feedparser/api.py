"""Fetching of feed content."""

from __future__ import annotations

import logging
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import unquote, urlparse

import aiohttp
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    FALLBACK_USER_AGENT,
    MAX_FEED_BYTES,
    REQUEST_HEADERS,
    REQUEST_TIMEOUT,
)
from .diagnostics import redact_url

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


class FeedparserApiError(Exception):
    """Raised when a feed cannot be fetched.

    `status` is the HTTP status when the server answered with an error, and
    None when there was no answer at all, so the config flow can tell a refused
    or missing feed apart from one it could not reach.
    """

    def __init__(self: FeedparserApiError, msg: str, status: int | None = None) -> None:
        """Initialize the error."""
        super().__init__(msg)
        self.status = status


class FeedTooLargeError(FeedparserApiError):
    """Raised when a feed is larger than MAX_FEED_BYTES."""

    def __init__(self: FeedTooLargeError, source: str) -> None:
        """Initialize the error for the URL or path the feed came from."""
        super().__init__(
            f"Error reading feed from {source}: it is larger than "
            f"{MAX_FEED_BYTES // 1024**2} MB",
        )


class FeedparserAPI:
    """Fetches raw feed content over HTTP(S) or from a local file."""

    def __init__(self: FeedparserAPI, hass: HomeAssistant) -> None:
        """Initialize the API client."""
        self.hass = hass

    async def async_fetch(self: FeedparserAPI, url: str) -> bytes:
        """Return the raw content of a feed.

        `file://` URLs are read from disk in the executor; everything else goes
        through Home Assistant's shared aiohttp session.
        """
        try:
            if urlparse(url).scheme == "file":
                return await self._async_read_file(url)
            return await self._async_get(url)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            # `from None`: the text of most of these errors repeats the URL, and
            # Home Assistant logs the whole chain at debug level.
            raise self._error(url, err) from None

    async def _async_get(self: FeedparserAPI, url: str) -> bytes:
        """Fetch a feed over HTTP(S).

        A 403 is tried once more with FALLBACK_USER_AGENT: a server that blocks
        the browser string, for its age or because it wants no browsers, often
        lets a plainly named client through.
        """
        try:
            return await self._async_request(url, REQUEST_HEADERS)
        except aiohttp.ClientResponseError as err:
            if err.status != HTTPStatus.FORBIDDEN:
                raise
            _LOGGER.debug(
                "%s refused the browser User-Agent, retrying",
                redact_url(url),
            )

        return await self._async_request(
            url,
            {**REQUEST_HEADERS, "User-Agent": FALLBACK_USER_AGENT},
        )

    async def _async_request(
        self: FeedparserAPI,
        url: str,
        headers: dict[str, str],
    ) -> bytes:
        """Send one GET and return the body, raising on an HTTP error status."""
        session = async_get_clientsession(self.hass)
        async with session.get(
            url,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
        ) as response:
            response.raise_for_status()
            # Counted while reading, not taken from Content-Length: a server may
            # leave that out, and it does not know the size after decompression.
            body = bytearray()
            async for chunk in response.content.iter_any():
                body += chunk
                if len(body) > MAX_FEED_BYTES:
                    raise FeedTooLargeError(redact_url(url))
            return bytes(body)

    @staticmethod
    def _error(url: str, err: Exception) -> FeedparserApiError:
        """Wrap a fetch failure, keeping the HTTP status when there was one.

        A private feed carries its token in the URL and a log gets pasted into
        issues, so the message has the redacted URL and the kind of error. Only
        a failed connection keeps its text: that names the host, not the URL.
        """
        status = err.status if isinstance(err, aiohttp.ClientResponseError) else None
        reason = type(err).__name__
        if status:
            reason = f"HTTP {status} ({reason})"
        elif isinstance(err, aiohttp.ClientConnectorError):
            reason = str(err)
        return FeedparserApiError(
            f"Error fetching feed from {redact_url(url)}: {reason}",
            status,
        )

    async def _async_read_file(self: FeedparserAPI, url: str) -> bytes:
        """Read a feed from a local `file://` URL."""
        path = Path(unquote(urlparse(url).path))
        # Without this any readable file on the host could be fetched and, if it
        # parses as a feed, exposed. Only paths under `allowlist_external_dirs`
        # (by default config/www and the media folders) are read. The check
        # resolves symlinks, so it runs in the executor.
        if not await self.hass.async_add_executor_job(
            self.hass.config.is_allowed_path,
            str(path),
        ):
            msg = (
                f"Error reading feed from {path}: the path is not allowed, add it "
                "to allowlist_external_dirs in the Home Assistant configuration"
            )
            raise FeedparserApiError(msg)
        try:
            content = await self.hass.async_add_executor_job(_read_capped, path)
        except OSError as err:
            msg = f"Error reading feed from {path}: {err}"
            raise FeedparserApiError(msg) from err
        if len(content) > MAX_FEED_BYTES:
            raise FeedTooLargeError(str(path))
        return content


def _read_capped(path: Path) -> bytes:
    """Read a file, but at most one byte more than a feed may have."""
    with path.open("rb") as file:
        return file.read(MAX_FEED_BYTES + 1)
