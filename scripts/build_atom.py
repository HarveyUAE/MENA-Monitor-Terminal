#!/usr/bin/env python3
"""Write feed.xml: an Atom feed of material events and the daily brief.

Readers subscribe once and get the stories that change Gulf risk, without opening the site. The feed holds the
latest daily brief and the material events in data/feed.json (a Gulf material label, or severity 4 and up), newest
first. Entry ids are stable, so a feed reader shows each event once and updates it in place when it grows.
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from news_evidence import citations

SITE = "https://harveyuae.github.io/MENA-Monitor-Terminal/"
TAG = "tag:harveyuae.github.io,2026:mena-monitor"
def _theatre_names():
    """Theatre names from data/taxonomy.json, so the feed reads the same as the site."""
    path = Path(__file__).resolve().parent.parent / "data" / "taxonomy.json"
    try:
        return {t["id"]: t["name"] for t in json.loads(path.read_text(encoding="utf-8"))["theatres"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


THEATRES = _theatre_names()
MAX_ENTRIES = 40


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def is_material(event: dict) -> bool:
    """Material: the collector gave it a material label, or it is rated severity 4 or 5."""
    return bool(event.get("material")) or int(event.get("severity") or 0) >= 4


def event_entry(event: dict) -> dict | None:
    key, title, updated = event.get("eventId") or event.get("key"), str(event.get("title") or "").strip(), _ts(event.get("last") or event.get("first"))
    if not key or not title or not updated:
        return None
    theatre = THEATRES.get(event.get("theatre"), "")
    label = (event.get("material") or {}).get("label") or event.get("tag") or ""
    sources = [s for s in event.get("sources") or [] if s]
    parts = [p for p in (label, theatre, f"severity {event['severity']}" if event.get("severity") else "") if p]
    if sources:
        parts.append(f"{len(sources)} {'newsroom' if len(sources) == 1 else 'newsrooms'}: {', '.join(sources[:5])}")
    return {
        "id": f"{TAG}:event:{key}",
        "title": title,
        "link": f"{SITE}#event/{key}",
        "updated": updated,
        "published": _ts(event.get("first")) or updated,
        "category": label,
        "summary": " · ".join(parts),
    }


def brief_entry(doc: dict) -> dict | None:
    brief = (doc or {}).get("brief") or {}
    date, title, updated = brief.get("date"), str(brief.get("title") or "").strip(), _ts(doc.get("generatedAt"))
    if not date or not title or not updated:
        return None
    body = str(brief.get("bottomLine") or brief.get("onePara") or "").strip()
    return {
        "id": f"{TAG}:brief:{date}",
        "title": f"Daily brief, {date}: {title}",
        "link": f"{SITE}#brief/{date}",
        "updated": updated,
        "published": updated,
        "category": "Daily brief",
        "summary": body,
    }


def build(feed: dict, brief: dict | None, now: datetime | None = None) -> str:
    entries = [e for e in (event_entry(ev) for ev in feed.get("events") or [] if is_material(ev)) if e]
    if feed.get("newsEvidenceSchema") == 2:
        ids = feed.get("briefClaimIds", [])
        selected = {row["approvedUpdate"]["claimId"]:
                    f"{row['approvedUpdate']['text']} (" + "; ".join(f"{ref['publisher']}: {ref['url']}" for ref in citations(row)) + ")"
                    for row in feed.get("items", []) if row.get("approvedUpdate")}
        lines = [selected[key] for key in ids if key in selected][:3]
        stamp = _ts(feed.get("lastSuccessfulCheck"))
        brief = ({"generatedAt": stamp.isoformat(), "brief": {
            "date": stamp.astimezone(timezone(timedelta(hours=4))).date().isoformat(),
            "title": "Regional wire brief", "bottomLine": " ".join(lines),
        }} if lines and stamp else {})
    b = brief_entry(brief or {})
    if b:
        entries.append(b)
    entries.sort(key=lambda e: e["updated"], reverse=True)
    entries = entries[:MAX_ENTRIES]
    updated = entries[0]["updated"] if entries else (_ts(feed.get("updated")) or now or datetime.now(timezone.utc))
    out = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<feed xmlns="http://www.w3.org/2005/Atom">',
        "  <title>MENA Monitor: material events and the daily brief</title>",
        "  <subtitle>Events that change Gulf risk, ranked by consequence, from public sources. Not investment advice.</subtitle>",
        f"  <id>{TAG}</id>",
        f'  <link rel="alternate" type="text/html" href="{SITE}"/>',
        f'  <link rel="self" type="application/atom+xml" href="{SITE}feed.xml"/>',
        f"  <updated>{_iso(updated)}</updated>",
        "  <author><name>MENA Monitor</name></author>",
    ]
    for e in entries:
        out += [
            "  <entry>",
            f"    <id>{escape(e['id'])}</id>",
            f"    <title>{escape(e['title'])}</title>",
            f'    <link rel="alternate" type="text/html" href="{escape(e["link"], {chr(34): "&quot;"})}"/>',
            f"    <published>{_iso(e['published'])}</published>",
            f"    <updated>{_iso(e['updated'])}</updated>",
        ]
        if e["category"]:
            out.append(f'    <category term="{escape(e["category"], {chr(34): "&quot;"})}"/>')
        if e["summary"]:
            out.append(f"    <summary>{escape(e['summary'])}</summary>")
        out.append("  </entry>")
    out.append("</feed>")
    return "\n".join(out) + "\n"


ALERTS_MAX = 30


def alert_reason(event: dict) -> str:
    """Why an event is an alert: severity 4 or 5, a developing story, or a material revision. Empty when it is not one."""
    if int(event.get("severity") or 0) >= 4:
        return "severity"
    if event.get("phase") in ("developing", "breaking"):
        return event["phase"]
    if event.get("material"):
        return "material"
    return ""


def alert_entry(event: dict) -> dict | None:
    key, title = event.get("eventId") or event.get("key"), str(event.get("title") or "").strip()
    reason, updated = alert_reason(event), _ts(event.get("last") or event.get("first"))
    if not key or not title or not updated or not reason:
        return None
    lead = next((r for r in event.get("timeline") or [] if r.get("title") == title), None) or (event.get("timeline") or [{}])[0]
    url = str(lead.get("url") or (event.get("items") or [""])[0] or "")
    return {
        "key": str(event.get("key") or key),
        "eventId": str(key),
        "title": title,
        "theatre": event.get("theatre") or "",
        "tag": event.get("tag") or "",
        "countries": [c for c in event.get("countries") or [] if isinstance(c, str)][:6],
        "severity": int(event.get("severity") or 0),
        "evidence": event.get("evidence"),
        "phase": event.get("phase") or "",
        "reason": reason,
        "label": (event.get("material") or {}).get("label") or "",
        "first": _iso(_ts(event.get("first")) or updated),
        "updated": _iso(updated),
        "url": url if url.startswith("https://") else "",
    }


def build_alerts(feed: dict, now: datetime | None = None) -> dict:
    """data/alerts.json: events the Changes log should surface (severity 4 or 5, developing, material), newest first."""
    rows = [a for a in (alert_entry(ev) for ev in feed.get("events") or []) if a]
    rows.sort(key=lambda a: (a["updated"], a["severity"]), reverse=True)
    stamp = _ts(feed.get("lastSuccessfulCheck") or feed.get("updated")) or now or datetime.now(timezone.utc)
    return {"generated": _iso(stamp), "alerts": rows[:ALERTS_MAX]}


def _write_if_changed(out: Path, text: str) -> None:
    if out.exists() and out.read_text(encoding="utf-8") == text:
        return
    fd, tmp = tempfile.mkstemp(dir=out.parent or ".", prefix=".atom-", suffix=out.suffix)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, out)


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--feed", default="data/feed.json")
    ap.add_argument("--brief", default="data/ai-brief.json")
    ap.add_argument("--out", default="feed.xml")
    ap.add_argument("--alerts", default="data/alerts.json", help="alerts JSON for the Changes log; empty to skip")
    args = ap.parse_args()
    feed = _load(Path(args.feed))
    if not feed.get("events"):
        print("No events in the feed; feed.xml left as it was.")
        return 0
    text = build(feed, _load(Path(args.brief)))
    _write_if_changed(Path(args.out), text)
    if args.alerts:
        _write_if_changed(Path(args.alerts), json.dumps(build_alerts(feed), ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
