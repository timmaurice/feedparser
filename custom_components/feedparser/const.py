"""Constants for the Feedparser integration."""

from __future__ import annotations

import logging
from datetime import timedelta

DOMAIN = "feedparser"

CONF_FEED_URL = "feed_url"
CONF_DATE_FORMAT = "date_format"
CONF_LOCAL_TIME = "local_time"
CONF_INCLUSIONS = "inclusions"
CONF_EXCLUSIONS = "exclusions"
CONF_SHOW_TOPN = "show_topn"
CONF_REMOVE_SUMMARY_IMG = "remove_summary_image"
CONF_MAX_TEXT_LENGTH = "max_text_length"

DEFAULT_DATE_FORMAT = "%a, %b %d %Y %I:%M %p"
DEFAULT_SCAN_INTERVAL = timedelta(hours=1)
# The recorder refuses to store a state whose attributes are larger than this
# (homeassistant.components.recorder.db_schema.MAX_STATE_ATTRS_BYTES).
MAX_STATE_ATTRS_BYTES = 16384

# The sensor attributes the recorder does not store. The recorder's size limit
# applies to what is left after these are taken out, which is why the oversize
# warning and diagnostics measure that and not the whole state. The state
# machine itself has no such limit, so these still reach the live state.
UNRECORDED_ATTRIBUTES = frozenset({"entries", "channel"})

# Everything the sensor exposes ends up in those attributes, so keep the default
# small - an unbounded default made the recorder reject the state on every poll.
# Users who want more entries can still raise show_topn.
DEFAULT_TOPN = 5

# The number the old default stood for: "keep every entry the feed offers". It
# is still what a YAML sensor without an explicit show_topn gets, and config
# entries carrying it were never given that value deliberately - the config flow
# materialised its own default into the entry - so the migration replaces it.
UNLIMITED_TOPN = 9999

# Fewer than one entry is not a feed anybody wants to look at, and a negative
# number used to slice the entry list from the end.
MIN_TOPN = 1

# Feed entries carry whole articles in `summary`/`content`. Cut the text at this
# many characters so a default sized feed stays well below the recorder limit.
# Set max_text_length to NO_TEXT_LIMIT to keep the full text.
DEFAULT_MAX_TEXT_LENGTH = 250
NO_TEXT_LIMIT = 0
TRUNCATION_SUFFIX = "..."

DATE_KEYS = ("published", "updated", "created", "expired")
# Every date is exposed twice: under its own key, formatted with the user's
# `date_format` for display, and under that key plus this suffix as ISO 8601
# with its UTC offset. The formatted one carries whatever the format asks for -
# the default has no zone at all - so the ISO one is what a card parses.
ISO_DATE_SUFFIX = "_iso"

# Values under these keys are URLs, identifiers or machine-readable dates -
# enclosure URLs in particular get long, and a truncated one is a broken one.
UNTRUNCATED_KEYS = frozenset(
    {"link", "image", "audio", "href", "url", "id", "guid"}
    | {f"{key}{ISO_DATE_SUFFIX}" for key in DATE_KEYS},
)

# UI configured entries store the scan interval as a plain number of minutes.
DEFAULT_SCAN_INTERVAL_MINUTES = int(DEFAULT_SCAN_INTERVAL.total_seconds() // 60)
MIN_SCAN_INTERVAL_MINUTES = 1
MAX_SCAN_INTERVAL_MINUTES = 10080  # one week

# Both quote styles, and `[^>]` rather than `.` so a tag broken over several
# lines is matched without the caller having to pass re.S. An unquoted `src=x`
# is still not matched - the summary this runs on has been through feedparser's
# sanitiser, which normalises the markup it keeps.
IMAGE_REGEX = r"<img[^>]*?src=[\"']([^\"']*)[\"'][^>]*?>"

# What the inclusions/exclusions pickers offer. Feeds carry whatever they like,
# so the field stays open for a custom value - these are the keys that are
# actually worth clicking, and having them as chips is what stops a typo from
# quietly filtering an entry down to nothing.
FILTERABLE_FIELDS = [
    "title",
    "link",
    "summary",
    "content",
    "image",
    "audio",
    "published",
    "updated",
    "author",
    "tags",
    "id",
]

REQUEST_TIMEOUT = 30
# The largest podcast feeds seen are around 20 MB (some 2,500 episodes). Anything
# far beyond that is a wrong URL - an episode's audio, a video - and reading it
# whole can take a small Home Assistant box out of memory.
MAX_FEED_BYTES = 50 * 1024 * 1024
# Some feeds only answer a browser (#1), so a browser is what the first request
# claims to be. A frozen browser string goes stale, though, and some servers
# reject an outdated Chrome with 403 (#7). Move the version forward now and then.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36"
)
# Sent instead when a server refuses the browser string with 403, so a feed does
# not stop working just because USER_AGENT has aged.
FALLBACK_USER_AGENT = (
    "HomeAssistant-Feedparser (+https://github.com/timmaurice/feedparser)"
)
REQUEST_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
}

_LOGGER = logging.getLogger(__name__)


def as_field_list(value: object) -> list[str]:
    """Return an inclusions/exclusions setting as a list of field names.

    Options used to be stored as the comma separated string the text field
    handed over while `data` held a list, so both shapes are still out there:
    entries written before the migration, and YAML.
    """
    if isinstance(value, str):
        return [field.strip() for field in value.split(",") if field.strip()]
    if isinstance(value, list | tuple):
        return [str(field).strip() for field in value if str(field).strip()]
    return []


def scan_interval_from_minutes(value: str | int | float | None) -> timedelta:
    """Convert a stored scan interval in minutes into a timedelta."""
    try:
        minutes = int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        _LOGGER.warning(
            "Invalid scan interval %s, falling back to %s minutes",
            value,
            DEFAULT_SCAN_INTERVAL_MINUTES,
        )
        minutes = DEFAULT_SCAN_INTERVAL_MINUTES
    minutes = min(max(minutes, MIN_SCAN_INTERVAL_MINUTES), MAX_SCAN_INTERVAL_MINUTES)
    return timedelta(minutes=minutes)
