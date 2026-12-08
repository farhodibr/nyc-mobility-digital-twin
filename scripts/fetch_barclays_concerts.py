# Databricks notebook source
"""Read the official Barclays Center concert listings and calendar entries."""

import gzip
import json
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from urllib.request import urlopen

HOST = "www.barclayscenter.com"
LISTING = f"https://{HOST}/events/category/concerts"
LOCATION_ID = 181


class VenueLinks(HTMLParser):
    def __init__(self, document, page, prefix):
        super().__init__()
        self.page = page
        self.prefix = prefix
        self.links = set()
        self.feed(document)
        self.close()

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href") if tag == "a" else None
        if href:
            url = urlsplit(urljoin(self.page, href))
            if url.scheme == "https" and url.netloc == HOST and url.path.startswith(self.prefix):
                self.links.add(url._replace(query="", fragment="").geturl())


def render(url):
    with urlopen(url, timeout=20) as response:
        body = response.read()
        if body.startswith(b"\x1f\x8b"):
            body = gzip.decompress(body)
        return body.decode("utf-8")


def fetch_concerts(*, limit=None):
    listing = VenueLinks(render(LISTING), LISTING, "/events/detail/")
    results = []
    for detail in sorted(listing.links)[:limit]:
        calendar = VenueLinks(render(detail), detail, "/events/ical/")
        slug = urlsplit(detail).path.rstrip("/").rsplit("/", 1)[-1]
        links = [url for url in calendar.links if urlsplit(url).path.split("/")[3] == slug]
        if len(links) != 1:
            raise ValueError(f"Expected one event-specific calendar link for {detail}")
        document = render(links[0]).replace("\r\n", "\n").replace("\n ", "").replace("\n\t", "")
        fields = dict(line.split(":", 1) for line in document.splitlines() if ":" in line)
        start = datetime.strptime(fields["DTSTART"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        results.append({
            "event_id": slug, "name": fields["SUMMARY"], "start_at_utc": start.isoformat(),
            "venue": "Barclays Center", "location_id": LOCATION_ID, "source_url": detail,
        })
    return sorted(results, key=lambda event: event["start_at_utc"])


if "dbutils" in globals():
    events = fetch_concerts()
    dbutils.notebook.exit(json.dumps({"venue": "Barclays Center", "event_count": len(events), "events": events}))
