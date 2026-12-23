"""Tests the feed fetching layer."""

from __future__ import annotations

import asyncio
import gzip
import logging
import traceback
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, cast

import aiohttp
import pytest
from aiohttp import web
from aiohttp.client_reqrep import ConnectionKey
from aiohttp.test_utils import TestServer

from custom_components.feedparser import api as api_module
from custom_components.feedparser.api import (
    FeedparserAPI,
    FeedparserApiError,
    FeedTooLargeError,
)
from custom_components.feedparser.const import FALLBACK_USER_AGENT, USER_AGENT

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant

# Constants, because a traceback quotes the test's own source lines.
TOKEN = "hunter2"
PRIVATE_URL = f"https://ex.com/f?token={TOKEN}"


class FakeConfig:
    """Stand-in for `hass.config` that allows a fixed set of directories."""

    def __init__(self: FakeConfig, allowed: Path | None) -> None:
        """Remember the one directory that is allowed, if any."""
        self.allowed = allowed

    def is_allowed_path(self: FakeConfig, path: str) -> bool:
        """Allow a path inside the allowed directory."""
        return self.allowed is not None and Path(path).is_relative_to(self.allowed)


class FakeHass:
    """Minimal stand-in for HomeAssistant: executor helper and path allow-list."""

    def __init__(self: FakeHass, allowed: Path | None = None) -> None:
        """Allow `allowed`, or nothing."""
        self.config = FakeConfig(allowed)

    @staticmethod
    async def async_add_executor_job(
        target: Callable[..., object],
        *args: object,
    ) -> object:
        """Run the target in the running loop's default executor."""
        return await asyncio.get_running_loop().run_in_executor(None, target, *args)


@pytest.fixture()
def api(tmp_path: Path) -> FeedparserAPI:
    """Return an API client whose fake hass allows `tmp_path`."""
    return FeedparserAPI(cast("HomeAssistant", FakeHass(tmp_path)))


def test_local_feed_is_read(api: FeedparserAPI, tmp_path: Path) -> None:
    """A file:// URL is read from disk."""
    feed = tmp_path / "feed.xml"
    feed.write_bytes(b"<rss/>")
    assert asyncio.run(api.async_fetch(feed.absolute().as_uri())) == b"<rss/>"


def test_local_feed_with_spaces_is_read(api: FeedparserAPI, tmp_path: Path) -> None:
    """A percent-encoded file:// URL is decoded before reading."""
    feed = tmp_path / "my feed.xml"
    feed.write_bytes(b"<rss/>")
    url = feed.absolute().as_uri()
    assert "%20" in url
    assert asyncio.run(api.async_fetch(url)) == b"<rss/>"


def test_missing_local_feed_raises(api: FeedparserAPI, tmp_path: Path) -> None:
    """A missing file:// target raises FeedparserApiError, not OSError."""
    missing = (tmp_path / "nope.xml").absolute().as_uri()
    with pytest.raises(FeedparserApiError):
        asyncio.run(api.async_fetch(missing))


def test_local_feed_outside_allowed_dirs_is_refused(tmp_path: Path) -> None:
    """A file:// path Home Assistant does not allow is never read."""
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    secret = tmp_path / "secret.xml"
    secret.write_bytes(b"<rss/>")
    api = FeedparserAPI(cast("HomeAssistant", FakeHass(allowed)))
    with pytest.raises(FeedparserApiError, match="not allowed"):
        asyncio.run(api.async_fetch(secret.absolute().as_uri()))


class FeedServer:
    """A local HTTP server that answers like the feed server in #7.

    It refuses the browser User-Agent with `browser_status` and serves a feed
    to anything else, and records the User-Agent of every request it gets.
    """

    def __init__(self: FeedServer, browser_status: int, other_status: int) -> None:
        """Remember the statuses to answer with."""
        self.browser_status = browser_status
        self.other_status = other_status
        self.user_agents: list[str] = []

    async def handle(self: FeedServer, request: web.Request) -> web.Response:
        """Answer one request."""
        user_agent = request.headers.get("User-Agent", "")
        self.user_agents.append(user_agent)
        status = self.browser_status if user_agent == USER_AGENT else self.other_status
        return web.Response(status=status, body=b"<rss/>")

    def fetch(
        self: FeedServer,
        monkeypatch: pytest.MonkeyPatch,
        path: str = "/feed.xml",
    ) -> bytes:
        """Fetch the served feed through FeedparserAPI."""

        async def run() -> bytes:
            app = web.Application()
            app.router.add_get("/feed.xml", self.handle)
            async with TestServer(app) as server, aiohttp.ClientSession() as session:
                monkeypatch.setattr(
                    api_module,
                    "async_get_clientsession",
                    lambda _: session,
                )
                api = FeedparserAPI(cast("HomeAssistant", FakeHass()))
                return await api.async_fetch(str(server.make_url(path)))

        return asyncio.run(run())


def test_the_browser_user_agent_is_tried_first(monkeypatch: pytest.MonkeyPatch) -> None:
    """A feed that accepts the browser string is fetched in one request."""
    server = FeedServer(browser_status=HTTPStatus.OK, other_status=HTTPStatus.OK)
    assert server.fetch(monkeypatch) == b"<rss/>"
    assert server.user_agents == [USER_AGENT]


def test_a_refused_browser_user_agent_is_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 403 for the browser string is retried with the fallback (#7)."""
    server = FeedServer(browser_status=HTTPStatus.FORBIDDEN, other_status=HTTPStatus.OK)
    assert server.fetch(monkeypatch) == b"<rss/>"
    assert server.user_agents == [USER_AGENT, FALLBACK_USER_AGENT]


def test_a_403_for_both_user_agents_keeps_its_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the fallback is refused too, the error says 403."""
    server = FeedServer(
        browser_status=HTTPStatus.FORBIDDEN,
        other_status=HTTPStatus.FORBIDDEN,
    )
    with pytest.raises(FeedparserApiError) as caught:
        server.fetch(monkeypatch)
    assert caught.value.status == HTTPStatus.FORBIDDEN
    assert len(server.user_agents) == 2  # noqa: PLR2004


def test_other_errors_are_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only a 403 says something about the User-Agent, a 404 does not."""
    server = FeedServer(
        browser_status=HTTPStatus.NOT_FOUND,
        other_status=HTTPStatus.OK,
    )
    with pytest.raises(FeedparserApiError) as caught:
        server.fetch(monkeypatch)
    assert caught.value.status == HTTPStatus.NOT_FOUND
    assert server.user_agents == [USER_AGENT]


def test_a_failed_fetch_does_not_log_the_token(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The URL's token is in no message, nor in the chain logged at debug level."""
    # Only our logger: the test server logs what it is asked for.
    caplog.set_level(logging.DEBUG, logger="custom_components.feedparser")
    server = FeedServer(
        browser_status=HTTPStatus.FORBIDDEN,
        other_status=HTTPStatus.SERVICE_UNAVAILABLE,
    )
    with pytest.raises(FeedparserApiError) as caught:
        server.fetch(monkeypatch, f"/feed.xml?token={TOKEN}")
    logged = "".join(traceback.format_exception(caught.value)) + caplog.text
    assert TOKEN not in logged
    assert "retrying" in logged
    assert "/feed.xml" in str(caught.value)
    assert "HTTP 503" in str(caught.value)


@pytest.mark.parametrize(
    ("err", "expected"),
    [
        (aiohttp.InvalidURL(PRIVATE_URL), "InvalidURL"),
        (
            aiohttp.ConnectionTimeoutError(f"timeout to {PRIVATE_URL}"),
            "ConnectionTimeoutError",
        ),
        (ValueError(PRIVATE_URL), "ValueError"),
    ],
)
def test_an_error_that_quotes_the_url_is_not_repeated(
    monkeypatch: pytest.MonkeyPatch,
    api: FeedparserAPI,
    err: Exception,
    expected: str,
) -> None:
    """An error whose own text has the URL is reported by its kind."""

    async def failing(*_: object) -> bytes:
        raise err

    monkeypatch.setattr(api, "_async_request", failing)
    with pytest.raises(FeedparserApiError) as caught:
        asyncio.run(api.async_fetch(PRIVATE_URL))
    logged = "".join(traceback.format_exception(caught.value))
    assert TOKEN not in logged
    assert expected in str(caught.value)


def test_a_failed_connection_still_says_why(api: FeedparserAPI) -> None:
    """The host and the reason carry no token and are what a user needs."""
    error = api._error(  # noqa: SLF001
        PRIVATE_URL,
        aiohttp.ClientConnectorError(
            ConnectionKey("ex.com", 443, True, True, None, None, None),  # noqa: FBT003
            OSError(61, "Connection refused"),
        ),
    )
    assert "Cannot connect to host ex.com:443" in str(error)
    assert "Connection refused" in str(error)
    assert TOKEN not in str(error)


def test_a_download_over_the_limit_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    """An endless body without a Content-Length is dropped, not read to the end."""
    monkeypatch.setattr(api_module, "MAX_FEED_BYTES", 100_000)
    server = FeedServer(browser_status=HTTPStatus.OK, other_status=HTTPStatus.OK)
    sent = 0

    async def endless(request: web.Request) -> web.StreamResponse:
        nonlocal sent
        response = web.StreamResponse()
        await response.prepare(request)
        while True:
            await response.write(b"x" * 10_000)
            sent += 10_000

    monkeypatch.setattr(server, "handle", endless)
    with pytest.raises(FeedTooLargeError):
        server.fetch(monkeypatch)
    assert sent < 100_000_000  # noqa: PLR2004


@pytest.mark.parametrize(("size", "fits"), [(100_000, True), (100_001, False)])
def test_the_limit_counts_the_decompressed_size(
    monkeypatch: pytest.MonkeyPatch,
    size: int,
    fits: bool,
) -> None:
    """A small gzip body can hold a huge feed; one of exactly the limit is read."""
    monkeypatch.setattr(api_module, "MAX_FEED_BYTES", 100_000)
    server = FeedServer(browser_status=HTTPStatus.OK, other_status=HTTPStatus.OK)

    async def zipped(_: web.Request) -> web.Response:
        return web.Response(
            body=gzip.compress(b"x" * size),
            headers={"Content-Encoding": "gzip"},
        )

    monkeypatch.setattr(server, "handle", zipped)
    if fits:
        assert server.fetch(monkeypatch) == b"x" * size
    else:
        with pytest.raises(FeedTooLargeError):
            server.fetch(monkeypatch)


def test_a_local_file_over_the_limit_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    api: FeedparserAPI,
    tmp_path: Path,
) -> None:
    """The limit holds for a file:// URL as well."""
    monkeypatch.setattr(api_module, "MAX_FEED_BYTES", 5)
    feed = tmp_path / "video.mp4"
    feed.write_bytes(b"123456")
    with pytest.raises(FeedTooLargeError):
        asyncio.run(api.async_fetch(feed.absolute().as_uri()))


def test_a_local_file_error_has_no_status(api: FeedparserAPI, tmp_path: Path) -> None:
    """Only an HTTP answer carries a status."""
    missing = (tmp_path / "nope.xml").absolute().as_uri()
    with pytest.raises(FeedparserApiError) as caught:
        asyncio.run(api.async_fetch(missing))
    assert caught.value.status is None
