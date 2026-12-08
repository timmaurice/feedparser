"""Sanitising of the values this integration hands to a dashboard.

`summary`, `content` and `subtitle` are rendered as HTML by the
[rss-accordion](https://github.com/timmaurice/lovelace-rss-accordion) card,
with `unsafeHTML`, and `title`, `author` and the entry URLs end up in the same
card. Relying on `feedparser`'s own `SANITIZE_HTML` for that does not hold:
that allow-list is only applied to values the feed declares as HTML. An Atom
`<summary type="text">`, an RSS `<title>` or an `<author>` are declared as
plain text, so their escaped markup is unescaped and handed over untouched -
`&lt;script&gt;` arrives as a live `<script>`.

Every string this integration exposes therefore goes through the allow-list
here, whatever the feed dialect and whatever the process-global
`feedparser.SANITIZE_HTML` happens to be set to.
"""

from __future__ import annotations

import html
import re
from typing import Any

# feedparser's sanitiser is not part of its public API, which is why the
# manifest pins the version. Importing it rather than writing a second HTML
# allow-list is deliberate: this is the same allow-list the library applies to
# HTML typed values, so a feed is sanitised identically in every dialect.
from feedparser.sanitizer import _sanitize_html
from feedparser.urls import make_safe_absolute_uri, resolve_relative_uris

# Values under these keys are URLs, not markup. Running them through the HTML
# sanitiser would escape the `&` of a query string; they are checked against
# feedparser's scheme allow-list instead, so a `javascript:` or `data:` URL
# cannot reach the `href` or `src` a card builds from them.
URL_KEYS = frozenset({"link", "image", "audio", "href", "url"})

# Values under these keys - and everything nested in them, like the `value` of
# a `content` item - are markup a card renders as HTML. Every other string is
# plain text: `title`, `author` and the like are bound as text, so an entity
# left in them shows up as a literal `&amp;`.
HTML_KEYS = frozenset(
    {
        "summary",
        "summary_detail",
        "content",
        "subtitle",
        "subtitle_detail",
        "description",
    },
)
# More escaping levels than any feed nests; see `plain_text`.
MAX_UNESCAPE_PASSES = 5
# Only entities closed by `;`: `html.unescape` alone also decodes legacy names
# like `&reg` or `&para`, which turned `?a=1&region=x` into `?a=1®ion=x`.
_ENTITY = re.compile(r"&(?:#[0-9]+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);")


def sanitize_html(value: str, base_url: str | None = None) -> str:
    """Return `value` with everything the allow-list rejects removed.

    With `base_url`, a relative `href` or `src` in what is left is joined with
    it. That runs after the allow-list, so only URLs it let through are
    resolved, and a link in a summary points at the feed's host and not at
    Home Assistant, like `link` and `links[].href` already do.
    """
    if "<" not in value:
        return value
    cleaned = _sanitize_html(value, "utf-8", "text/html")
    if base_url:
        return resolve_relative_uris(cleaned, base_url, "utf-8", "text/html")
    return cleaned


def plain_text(value: str) -> str:
    """Return `value` as plain text that the allow-list would leave untouched.

    The sanitiser only runs on a value that contains `<` and then escapes its
    `&`, so a title used to come out as text or as HTML depending on that one
    character. Unescaping its result gives plain text either way. One unescape
    can surface markup a feed escaped twice, so this repeats until the text no
    longer changes: what is left passes the allow-list even if a consumer
    renders it as HTML after all.
    """
    for _ in range(MAX_UNESCAPE_PASSES):
        text = _ENTITY.sub(lambda m: html.unescape(m.group()), sanitize_html(value))
        if text == value:
            return text
        value = text
    # Still changing: hand over the escaped form rather than risk live markup.
    return sanitize_html(value)


def safe_url(value: str) -> str:
    """Return `value` if it is a URL a browser may be pointed at, else "".

    The value is stripped first: `make_safe_absolute_uri` splits the scheme off
    the raw string, so a leading space is enough to walk a `javascript:` URL
    past it, while browsers ignore that whitespace.
    """
    return make_safe_absolute_uri(value.strip())


def sanitize_value(
    key: str,
    value: Any,  # noqa: ANN401
    base_url: str | None = None,
    *,
    as_html: bool = False,
) -> Any:  # noqa: ANN401
    """Sanitise one value of an entry, recursing into lists and dicts.

    Nested values carry their own key - the `href` of a link, the `url` of a
    media item - so the URL rule applies at every depth. Whether a string is
    markup or plain text is decided by the outermost key it sits under.
    """
    as_html = as_html or key in HTML_KEYS
    if isinstance(value, str):
        if key in URL_KEYS:
            return safe_url(value)
        return sanitize_html(value, base_url) if as_html else plain_text(value)
    if isinstance(value, list):
        return [sanitize_value(key, item, base_url, as_html=as_html) for item in value]
    if isinstance(value, dict):
        return {
            nested: sanitize_value(nested, item, base_url, as_html=as_html)
            for nested, item in value.items()
        }
    return value


def sanitize_mapping(
    values: dict[str, Any],
    base_url: str | None = None,
) -> dict[str, Any]:
    """Return a copy of an entry or channel with every value sanitised.

    A top level URL the allow-list rejects drops out entirely rather than
    staying behind as an empty string: `image` and `link` are read as "there is
    one", and an empty one renders as a broken image or a dead link.
    """
    sanitized: dict[str, Any] = {}
    for key, value in values.items():
        cleaned = sanitize_value(key, value, base_url)
        if key in URL_KEYS and isinstance(value, str) and value and not cleaned:
            continue
        sanitized[key] = cleaned
    return sanitized
