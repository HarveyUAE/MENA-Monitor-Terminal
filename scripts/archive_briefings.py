#!/usr/bin/env python3
"""Retain source metadata and the latest pilot evidence for shareable briefing links."""
import argparse
from datetime import datetime, timedelta, timezone

from event_monitor import ROOT, load_json, write_json
from fetch_feeds import canonical_url, held_news_urls, mentions_held, moderation_revision, news_url_allowed, to_utc
from publisher_dates import key, redate

DATA = ROOT / "data"
WIRE_FIELDS = ("title", "t", "source", "url", "reportingOrigin", "theatre", "tag", "label",
               "grade", "story", "eventKey", "eventId", "weight", "firstSeenAt", "sourceId", "sourceVersion", "approvedUpdate", "correction", "contested", "undated")


def wire_archive(feed, previous, now, holds, approved_reviews=None):
    cutoff = now - timedelta(days=7)
    rows = {}
    for raw in redate([*previous.get("items", []), *feed.get("items", [])], feed.get("publisherDates")):
        published, first = to_utc(raw.get("t")), to_utc(raw.get("firstSeenAt"))
        url = canonical_url(raw.get("url"))
        if url and published and first and first < published and key(url):   # Google dated it after the wire first carried it
            doubt = published - first > timedelta(days=1) and not (feed.get("publisherDates") or {}).get(key(url))
            published, raw = first, {**raw, "t": raw["firstSeenAt"], **({"undated": True} if doubt else {})}
        if raw.get("undated") and (feed.get("publisherDates") or {}).get(key(url)):   # confirmed since
            raw = {k: v for k, v in raw.items() if k != "undated"}
        if not url or not published or not cutoff <= published <= now + timedelta(hours=1):
            continue
        if raw.get("title") and news_url_allowed(raw, holds):
            row = {key: raw[key] for key in WIRE_FIELDS if key in raw}
            claim = row.get("approvedUpdate") or {}
            withdrawn = (approved_reviews is not None and claim.get("kind") == "reviewed-claim"
                         and claim.get("reviewId") not in approved_reviews)
            expired = ("expiresAt" in claim and not (
                (start := to_utc(claim.get("reviewedAt"))) and (end := to_utc(claim.get("expiresAt")))
                and start <= now < end and end - start <= timedelta(days=7)))
            if withdrawn or expired or mentions_held(claim, holds):
                row.pop("approvedUpdate", None)
            rows[url] = row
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
    args_extra = {}
    if kind == "wire":
        from reviewed_evidence import load_reviews, select_reviews
        try:
            current, _ = select_reviews(load_reviews(), now, lambda ref: news_url_allowed(ref, holds), to_utc)
            args_extra["approved_reviews"] = {row["id"] for row in current.values()}
        except (OSError, ValueError, AttributeError):
            args_extra["approved_reviews"] = set()
    data = build(load_json(DATA / source), previous, now, holds, **args_extra)
    if data != previous:
        write_json(path, data)


if __name__ == "__main__":
    main()
