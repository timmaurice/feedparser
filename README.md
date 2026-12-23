# A better Feedparser

RSS feed custom component for [Home Assistant](https://www.home-assistant.io/) which can be used in conjunction with the custom Lovelace [rss-accordion](https://github.com/timmaurice/lovelace-rss-accordion)

[![GitHub Release][releases-shield]][releases]
[![GitHub All Releases][downloads-shield]][releases]
[![License][license-shield]](LICENSE.md)

![Project Maintenance][maintenance-shield]
[![GitHub Activity][commits-shield]][commits]

[![Discord][discord-shield]][discord]
[![Community Forum][forum-shield]][forum]

<!-- ha-marketplace:exclude-start -->

## Installation

[![Marketplace / HACS](https://img.shields.io/badge/Marketplace%20%2F%20HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/marketplace/)

This integration is not in the default catalog, so it is added as a custom repository. The button does that in whichever your Home Assistant has: the **Marketplace** from Home Assistant 2026.11, HACS before.

[![Open this repository in the Marketplace or HACS of your Home Assistant instance.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?category=Integration&repository=feedparser&owner=timmaurice)

**Marketplace (Home Assistant 2026.11 and newer):** Once the button has added the repository, click **Install**. The integration can be set up right away, without a restart. Updates for a repository added this way need a connected GitHub account (device sign-in, public data only) and are checked every 48 hours.

**HACS (before 2026.11):**

1. Open HACS, choose **⋮** → **Custom repositories** and add `https://github.com/timmaurice/feedparser` with the type **Integration**, or use the button above.
2. Open **A better Feedparser** and click **Download**.
3. Restart Home Assistant.

<!-- ha-marketplace:exclude-end -->

## Configuration

### Via UI (Recommended)

1. Go to **Settings > Devices & Services**.
2. Click **Add Integration** and search for **"A better Feedparser"**.
3. Enter the name and URL of your RSS feed.
4. Once added, you can click **Configure** on the integration entry to adjust settings like the update interval, date format, inclusions, and exclusions.

The URL is fetched while you add the feed and the response has to parse as
RSS or Atom. A reachable address that is an ordinary web page is rejected with
"does not serve an RSS or Atom feed" instead of becoming an entry whose sensor
sits at 0 forever. Anything larger than 50 MB is refused as well, here and on
every poll; the biggest podcast feeds are around 20 MB.

The **Update interval** is set in minutes and applies per feed, so a feed that changes every few minutes and one that changes every few hours can be polled at different rates. It defaults to 60 minutes. Feeds added before this option existed keep polling at the 60 minute default until you change it.

### Moving a feed to a new URL

Use **Reconfigure** on the integration entry (the three dot menu next to the
feed) to point it at a different URL. The new address is fetched and has to
parse as a feed, the same way it does when you add one, and a URL another feed
entry already watches is refused.

Everything else stays: the sensor keeps its entity id, its history, its name
and its area, so the cards, templates and automations that name it keep
working. Before this, the only way to change the URL was to delete the feed and
add it again, which mints a new entity id and leaves the old one behind.

This is for a feed that has moved — a new domain, a reverse proxy in front of a
self hosted one, a changed subscription token. Pointing an entry at an entirely
different publication works, but the recorder history the sensor carries is
then the history of the old feed.

YAML feeds are reconfigured by editing `configuration.yaml`. Note that changing
`feed_url` there is a new entity id, because a YAML sensor's identity is
derived from its URL and name — see
[Entities, devices and diagnostics](#entities-devices-and-diagnostics).

### Reading a feed from a local file

A `file://` URL reads the feed from a file on the Home Assistant host, for
example one that a script writes. Only folders listed in
[`allowlist_external_dirs`](https://www.home-assistant.io/integrations/homeassistant/#allowlist_external_dirs)
can be read; by default that is the `www` folder in the config directory and the
media folders. A path anywhere else is refused with "the path is not allowed",
so the integration cannot be used to read arbitrary files from the host.

```yaml
homeassistant:
  allowlist_external_dirs:
    - /config/feeds
```

Feeds that read a file outside these folders stopped working with this change;
add their folder to `allowlist_external_dirs` and restart Home Assistant.

### Via configuration.yaml (Legacy)

```yaml
sensor:
  - platform: feedparser
    name: Engineering Feed
    feed_url: "https://www.sciencedaily.com/rss/matter_energy/engineering.xml"
    date_format: "%a, %d %b %Y %H:%M:%S %Z"
    scan_interval:
      hours: 3
    inclusions:
      - title
      - link
      - summary
      - image
      - audio
      - published
    exclusions:
      - language

  # Configuration of the second sensor tracking a different RSS feed
  - platform: feedparser
    name: Algemeen
    feed_url: https://www.nu.nl/rss/Algemeen
    local_time: true
    show_topn: 1
```

If you wish the integration to look for enclosures in the feed entries, add `image` to `inclusions` list. Do not use `enclosure`.

`image`, `audio` and `link` are derived from the feed entry rather than copied
out of it, and they follow the same rule as every other key: `inclusions`
restricts, so once you set it, name them there to get them; `exclusions` drops
them. The `image` of the feed itself, in the `channel` attribute, is filtered
the same way.
The integration tries to get the link to an image for the given feed item and stores it under the attribute named `image`. If it fails to find it, it assigns the Home Assistant logo to it instead.

A date the parsers cannot read is left out of the entry rather than replaced
with the current time: a substituted date made the entry look as if it had just
been published and moved on every poll. The log names the value that could not
be parsed.

Note that the original `pubDate` field is available under `published` attribute for the given feed entry. Other date-type values that can be available are `updated`, `created` and `expired`. Please refer to [the documentation of the original feedparser](https://feedparser.readthedocs.io/en/latest/date-parsing.html) library.

Each of these dates is exposed twice, in the entries and in `channel` alike:

| attribute                       | example                     | meant for |
| :------------------------------ | :-------------------------- | :-------- |
| `published`, `updated`, …       | `Tue, Jan 13 2026 03:36 PM` | display - formatted with `date_format`, in UTC or, with `local_time`, in Home Assistant's time zone |
| `published_iso`, `updated_iso`, … | `2026-01-13T15:36:00+00:00` | cards, templates and automations - ISO 8601 with the UTC offset, whatever `date_format` says |

The formatted value only carries what `date_format` asks for, and the default
has no time zone in it, so parse the `_iso` value rather than the formatted one
when you sort, compare or compute an age. It follows its date through
`inclusions` (including `published` gets you `published_iso` too) and can be
dropped on its own by naming it, e.g. `published_iso`, in `exclusions`.

**Configuration variables:**

| key                          | description                                                            |
| :--------------------------- | :--------------------------------------------------------------------- |
| **platform (Required)**      | The platform name                                                      |
| **name (Required)**          | Name your feed                                                         |
| **feed_url (Required)**      | The RSS feed URL                                                       |
| **date_format (Optional)**   | strftime date format for date strings **Default** `%a, %b %d %Y %I:%M %p` |
| **local_time (Optional)**    | Whether to convert date into local time **Default** false              |
| **show_topn (Optional)**     | How many entries to fetch from the feed. **Default** in YAML: all entries |
| **max_text_length (Optional)** | Characters kept per text field, `0` keeps the full text **Default** `250` |
| **inclusions (Optional)**    | List of fields to include from populating the list                     |
| **exclusions (Optional)**    | List of fields to exclude from populating the list                     |
| **scan_interval (Optional)** | Update interval as a time period, e.g. `hours: 3` **Default** 1 hour   |

---

Note: Will return all fields if no inclusions or exclusions are specified

In the UI, **Inclusions** and **Exclusions** are pickers: the common field names
are offered for selection and anything else can still be typed in, and the
choice is stored as a list — the same shape YAML uses. Entries configured
before this, whose options held a comma separated string, are converted on
upgrade and keep filtering exactly as they did.

### HTML in summaries

`summary`, `content` and `subtitle` keep the publisher's HTML — that is what
the [rss-accordion](https://github.com/timmaurice/lovelace-rss-accordion) card
renders, with `unsafeHTML`. Every value the sensor exposes is run through an
allow-list first: `<script>` and `<style>` elements, event handler attributes
such as `onerror` and `javascript:` URLs are removed, from `summary`,
`content` and `subtitle` as well as from `title`, `author` and the feed level
values in `channel`.

`feedparser` applies that allow-list on its own, but only to values a feed
declares as HTML. An Atom `<summary type="text">`, an RSS `<title>` and an
`<author>` are declared as plain text, and their escaped markup was unescaped
and passed on live. The integration therefore sanitises its own output rather
than relying on the library's `SANITIZE_HTML` flag — which is a process-wide
global anything else in Home Assistant can switch off. `tests/test_sanitize.py`
pins this per feed dialect, including with that flag turned off.

The `link`, `image` and `audio` URLs are rendered as an `href` or a `src`, so
they are checked against the same scheme allow-list: a `javascript:` or `data:`
URL is dropped rather than handed to the card.

None of this makes the markup trustworthy. It is publisher content that ends up
in a dashboard, and anything reading these attributes should treat it as such.

### Entities, devices and diagnostics

Each feed added through the UI gets a device of its own, named after the feed
and linking to the feed URL, with the sensor as its single entity. The device
is a service device, so Home Assistant lists it under the integration's
services rather than its devices; a feed that was set up before keeps the same
device, with its area and name. The entity keeps the name and the entity id it
already had.

YAML feeds now have a stable unique id as well, so they show up in the entity
registry and can be renamed, hidden or assigned to an area like any other
entity. As long as you leave `name` and `feed_url` alone, the sensor keeps the
entity id it has always had, along with the area, icon and name you gave it.

The id is derived from `feed_url` **and** `name`, because two YAML sensors may
watch the same feed under different names and a shared unique id would make
Home Assistant drop the second one. The price is that editing either of them
is a new identity: the renamed sensor comes up as a new entity — with a new
entity id, and without the area, icon or rename you had set — while the old
registry entry stays behind as an unavailable one holding the old entity id.
The same is true of a feed you remove from `configuration.yaml`. Delete the
leftover entry under **Settings > Devices & Services > Entities**; nothing else
is needed, and the old entity's recorder history stays with it.

If you want a rename to keep the sensor's identity, use a UI entry instead:
those are identified by the config entry, so their name is free to change.

A **Download diagnostics** button on the config entry reports the settings in
effect, whether the last poll succeeded, how many entries and which keys came
out of it, and how large the state attributes are compared with the recorder's
limit. The feed URL is reported without its query string, its userinfo and any
part of its path that looks like a token, and the entry texts are not included.
The log is redacted the same way.

### Which feed a sensor polls

Each sensor carries the URL it polls in a `feed_url` attribute, so it can be
read from a template, from **Developer tools > States** or from a card without
opening the feed's configuration:

```jinja
{{ state_attr('sensor.my_feed', 'feed_url') }}
```

A private feed carries its subscription token in that URL, and state attributes
are recorded and readable by anyone who can see the entity — which is the same
audience that can already open the entry's configuration page. Diagnostics is
the exception and still redacts it, and so does the log, because both are meant
to be pasted into an issue.

### Keeping the state attributes small

The entries end up in the `entries` state attribute. Home Assistant's recorder
drops the attributes of a state whose *recorded* attributes are larger than
16 KiB. `entries` and `channel` are excluded from the recorder (a card reads them
from the live state), so only the small `feed_url` counts towards that limit and
a verbose feed no longer costs the history its attributes. The integration logs a
warning only if the recorded part is over the limit, which in practice takes an
extremely long feed URL. The live state itself has no such limit, but a smaller
`entries` attribute still makes for lighter cards and websocket traffic. Two
settings keep it small:

- `show_topn` — how many entries are exposed. Feeds added through the UI default
  to the newest **5**. YAML sensors are **not** capped: the sensor's state is the
  number of entries, so a default would change the meaning of an existing
  recorder history and of any template comparing that state. A YAML sensor keeps
  every entry until you set `show_topn` yourself.
- `max_text_length` — how many characters of long text such as `summary` or
  `content` are kept, **250** by default. Values that fit are stored unchanged;
  longer ones are cut at a tag boundary and any markup left open is closed
  again, so a truncated summary is never a half written tag. Set it to `0` to
  switch the shortening off and keep the full article text — sensible for a
  short feed with narrow `inclusions`.

ISO dates (`published_iso` and the like) are never shortened; each costs about
45 bytes per entry. A feed right at the limit whose consumers only show the
formatted date can drop them with `exclusions`.

If the attributes are too large anyway, the integration logs a warning naming
the size and the limit, so the reason for an empty history is visible in the log.

Feeds that were added through the UI before the `show_topn` default existed were
stored with the old value of `9999` — the form's default, not a choice anyone
made. Those are migrated to `5` on upgrade. A stored `show_topn` below `1` is
migrated to `5` as well: the form rejects those now, and a `0` or a negative
number left the sensor with no entries at all, which could only be undone by
opening the options. A `show_topn` you picked yourself is never changed.

Due to how `custom_components` are loaded, it is normal to see a `ModuleNotFoundError` error on first boot after adding this, to resolve it, restart Home-Assistant.

[commits-shield]: https://img.shields.io/github/commit-activity/y/timmaurice/feedparser.svg?style=flat-square
[commits]: https://github.com/timmaurice/feedparser/commits/master
[discord]: https://discord.gg/Qa5fW2R
[discord-shield]: https://img.shields.io/discord/330944238910963714.svg?style=flat-square
[forum-shield]: https://img.shields.io/badge/community-forum-brightgreen.svg?style=flat-square
[forum]: https://community.home-assistant.io/t/custom-component-rss-feed-parser/64637
[license-shield]: https://img.shields.io/github/license/timmaurice/feedparser.svg?style=flat-square
[maintenance-shield]: https://img.shields.io/badge/maintainer-Tim%20Bayer%20%40timmaurice-blue.svg?style=flat-square
[releases-shield]: https://img.shields.io/github/release/timmaurice/feedparser.svg?style=flat-square
[downloads-shield]: https://img.shields.io/github/downloads/timmaurice/feedparser/total.svg?style=flat-square
[releases]: https://github.com/timmaurice/feedparser/releases
