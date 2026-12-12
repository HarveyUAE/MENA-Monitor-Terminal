#!/usr/bin/env python3
"""Retain source metadata and the latest pilot evidence for shareable briefing links."""
import argparse
from datetime import datetime, timedelta, timezone

from event_monitor import ROOT, load_json, write_json
from fetch_feeds import canonical_url, held_news_urls, moderation_revision, news_url_allowed, to_utc

DATA = ROOT / "data"
WIRE_FIELDS = ("title", "t", "source", "url", "reportingOrigin", "theatre", "tag", "label",
               "grade", "story", "eventKey", "eventId", "weight", "firstSeenAt", "sourceId", "sourceVersion", "approvedUpdate", "correction")


def wire_archive(feed, previous, now, holds):
    cutoff = now - timedelta(days=7)
    rows = {}
    for raw in [*previous.get("items", []), *feed.get("items", [])]:
        published = to_utc(raw.get("t"))
        url = canonical_url(raw.get("url"))
        if not url or not published or not cutoff <= published <= now + timedelta(hours=1):
            continue
        if raw.get("title") and news_url_allowed(raw, holds):
            rows[url] = {key: raw[key] for key in WIRE_FIELDS if key in raw}
    return {"version": 1, "curatedOnly": bool(holds), "moderationRevision": moderation_revision(holds), "items": sorted(rows.values(), key=lambda row: row["t"], reverse=True)}


def situation_archive(snapshot, previous, now, holds):
    cutoff = now - timedelta(days=30)
    events = {}
    for event in [*previous.get("events", []), *snapshot.get("events", [])]:
        latest = to_utc(event.get("latestReportAt"))
        rows = event.get("reports", [])
        if latest and latest >= cutoff and rows and all(news_url_allowed(row, holds) for row in rows):
            events[event["id"]] = event
    return {"version": 1, "curatedOnly": bool(holds), "moderationRevision": moderation_revision(holds), "events": sorted(events.values(), key=lambda ev: ev["id"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("wire", "situation"))
    kind = parser.parse_args().kind
    now = datetime.now(timezone.utc)
    holds = held_news_urls()
    source, output, build = {
        "wire": ("feed.json", "wire-archive.json", wire_archive),
        "situation": ("situation.json", "situation-archive.json", situation_archive),
    }[kind]
    path = DATA / output
    previous = load_json(path)
    data = build(load_json(DATA / source), previous, now, holds)
    if data != previous:
        write_json(path, data)


if __name__ == "__main__":
    main()
