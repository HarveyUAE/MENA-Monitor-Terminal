#!/usr/bin/env python3
"""Collect a small MENA pilot and publish a dated, source-linked event snapshot."""
import argparse
import hashlib
import http.client
import json
import math
import os
import re
import sys
import tempfile
import zlib
import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

from fetch_feeds import (
    canonical_url, clean, clean_summary, fetch, held_news_urls, iso, news_url_allowed,
    parse, reader_safe_title, reporting_origin, to_utc,
)

ROOT = Path(__file__).resolve().parents[1]
SCOPES = {
    "hormuz": "Strait of Hormuz",
    "redsea": "Red Sea and Suez",
    "sanctions": "Gulf sanctions",
}
UKMTO = "https://www.ukmto.org/recent-incidents"
UKMTO_FEED = "https://sccd.royalnavy.mod.uk/api/ukmto/all"
OFAC = "https://ofac.treasury.gov/recent-actions"
OFAC_LIST = OFAC + "/index.json"
SOURCES = {
    "ukmto": ("UKMTO", UKMTO, ("hormuz", "redsea"), True),
    "ofac": ("OFAC", OFAC, ("sanctions",), True),
    "ft": ("Financial Times", "https://www.ft.com/middle-east-north-africa?format=rss", ("hormuz", "redsea", "sanctions"), False),
    "monitor": ("Al-Monitor", "https://www.al-monitor.com/rss", ("hormuz", "redsea", "sanctions"), False),
    "aj": ("Al Jazeera English", "https://www.aljazeera.com/xml/rss/all.xml", ("hormuz", "redsea", "sanctions"), False),
    "national": ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/news/mena/?outputType=xml", ("hormuz", "redsea", "sanctions"), False),
    "gcap": ("gCaptain", "https://gcaptain.com/feed/", ("hormuz", "redsea"), False),
    "bbc": ("BBC News", "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml", ("hormuz", "redsea", "sanctions"), False),
    "f24": ("France 24", "https://www.france24.com/en/middle-east/rss", ("hormuz", "redsea", "sanctions"), False),
}
HORMUZ = re.compile(r"\b(?:Hormuz|Khasab|Musandam|Fujairah|Jask|Bandar Abbas|Persian Gulf|Arabian Gulf|Gulf of Oman)\b|هرمز|خصب|الفجيرة", re.I)
REDSEA = re.compile(r"\b(?:Red Sea|Gulf of Aden|Bab el.Mandeb|Bab al.Mandab|Suez|Balhaf|Houthi\w*|Yemen\w*)\b|البحر الأحمر|باب المندب|خليج عدن|السويس|الحوثي", re.I)
MARITIME = re.compile(r"\b(?:ship\w*|vessel\w*|tanker\w*|transit\w*|choke\w*|blockade|port\w*|piracy|freight|insurance|projectile\w*)\b|سفين|ناقل|ملاح|الشحن|مضيق|موان|حصار", re.I)
SANCTIONS = re.compile(r"\b(?:sanction\w*|designat\w*|OFAC|asset freeze|export controls?)\b|عقوبات|تجميد أصول", re.I)
GULF = re.compile(r"\b(?:Iran\w*|Iraq\w*|Yemen\w*|Houthi\w*|Saudi\w*|Riyadh|Gulf|UAE|Emirat\w*|Dubai|Oman\w*|Qatar\w*|Kuwait\w*|Bahrain\w*)\b|إيران|العراق|اليمن|الخليج|الإمارات|السعودية|قطر|عمان|البحرين|الكويت", re.I)
ROUNDUP = re.compile(
    r"\band other (?:middle east|mideast|regional|world) (?:news|updates|developments)\b"
    r"|\bnews round[ -]?up\b|[،؛].{0,35}\bوالسعودية تعلن",
    re.I,
)
HOUR = timedelta(hours=1)
WINDOW = timedelta(days=7)
CLUSTER_WINDOW = timedelta(hours=36)
# Keep sources reviewed against the original notice or reporting together.
# Headlines alone cannot safely attach other reports to these specific incidents.
# Require the reviewed headline for the rolling live blog, which can change topic.
MINE_WIRE = "https://gcaptain.com/irans-revolutionary-guards-say-three-oil-tankers-hit-naval-mines-in-strait-of-hormuz/"
MINE_LIVE_BLOG = "https://www.thenationalnews.com/news/mena/2026/12/04/live-iran-war-strait-of-hormuz/"
MINE_LIVE_HEADLINE = "Middle East latest: IRGC says three oil tankers hit naval mines in Strait of Hormuz"
REVIEWED_REPORTS = {
    UKMTO + "#8691109d-7385-4cce-8b5e-6c0595755e1c": "229-26",
    "https://gcaptain.com/lng-carrier-struck-by-projectile-in-strait-of-hormuz/": "229-26",
    MINE_WIRE: "irgc-2026-12-04",
    MINE_LIVE_BLOG: "irgc-2026-12-04",
    UKMTO + "#bf775019-4101-4a1e-904b-b38eff9cb0d7": "225-26",
    "https://gcaptain.com/armed-individuals-exit-ship-off-yemen-with-crew-safe/": "225-26",
    "https://www.thenationalnews.com/news/gulf/2026/11/29/uae-based-cargo-ship-briefly-seized-by-armed-men-in-gulf-of-aden/": "225-26",
}
MATERIAL = {
    "hormuz": {
        "impact": "A sustained change in passage would affect tanker and LNG schedules and could raise shipping or insurance costs.",
        "watch": "Compare the next dated transit count with its own baseline and check for a follow-up maritime notice.",
    },
    "redsea": {
        "impact": "A sustained disruption could change route choices, voyage times and costs for Red Sea and Suez traffic.",
        "watch": "Watch for a revised maritime notice and dated passage figures that distinguish rerouting from a temporary delay.",
    },
    "sanctions": {
        "impact": "A relevant new action may change the screening or transaction review for affected parties and activities.",
        "watch": "Check the original notice and instrument for scope, status, and any stated effective date.",
    },
}


def changed_key(*values):
    data = json.dumps(values, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()[:20]


# "Houthis of the Caribbean" is about Cuba. A title set elsewhere needs a place on these routes too.
ELSEWHERE = re.compile(r"\b(?:Cuba\w*|Caribbean|Venezuela\w*|Black Sea|Baltic|South China Sea|Taiwan\w*)\b", re.I)
ON_ROUTE = re.compile(r"\b(?:Hormuz|Gulf|Red Sea|Bab el.Mandeb|Suez|Aden|Yemen|Iran\w*|Saudi|UAE|Oman)\b", re.I)


def classify(title, summary="", official=False):
    if ELSEWHERE.search(title) and not ON_ROUTE.search(title):
        return ""
    context = title + " " + summary
    # A bill that would name a state an enemy "designates" too, and adds nothing to a sanctions list.
    if not official and re.search(r"\bbill\b|\benemy (?:state|country|entity)\b", title, re.I) and not re.search(r"\bsanction\w*|\bOFAC\b", title, re.I):
        title = re.sub(r"\bdesignat\w*", "", title, flags=re.I)
    if SANCTIONS.search(title) and GULF.search(context):
        return "sanctions"
    if official or MARITIME.search(title) or HORMUZ.search(title) and MARITIME.search(summary):
        if HORMUZ.search(context):
            return "hormuz"
        if REDSEA.search(context):
            return "redsea"
    return ""


def article(source, title, url, published, summary="", topic=None, precision="minute", record=None):
    publisher, _, _, official = SOURCES[source]
    normalized = canonical_url(url)
    scope = topic or classify(title, summary, official)
    if not scope or not normalized or not to_utc(published) or not reader_safe_title(title):
        return None
    return {
        "id": changed_key(normalized),
        "title": title,
        "url": normalized,
        "publisher": publisher,
        "origin": publisher if official else reporting_origin(publisher, summary),
        "source": source,
        "scope": scope,
        "publishedAt": published,
        "precision": precision,
        "language": "en",
        "kind": "official" if official else "report",
        "excerpt": clean_summary(summary, title, 250),
        "recordId": record,
    }


def ofac_rows(body):
    """OFAC's own list of actions, newest first. The page at OFAC fills itself from this file with a script."""
    actions = json.loads(body)
    if not isinstance(actions, list):
        raise ValueError("Not a list of OFAC actions")
    entries, matched = [], 0
    for action in actions[:200]:
        match = re.fullmatch(r"/recent-actions/(\d{8})(?:[-_]\d+)?/?", str(action.get("url") or "")) if isinstance(action, dict) else None
        title = clean(action.get("title"), 300) if match else ""
        if not title:
            continue
        matched += 1
        href = action["url"].rstrip("/")   # the form kept in earlier snapshots
        date = datetime.strptime(match[1], "%Y%m%d").date().isoformat()
        entries.append(article("ofac", title, urljoin(OFAC, href), date, precision="day", record=href))
    if not matched:
        raise ValueError("No action records in the list")
    return [entry for entry in entries if entry]


# Each sea UKMTO names, as [south, west, north, east]. Its coordinates are typed by hand: notice 261 of 2026, 7 miles off Khor
# Fakkan, was given 65.48E for 56.48E. A position outside the sea in the same notice is not used.
UKMTO_SEAS = (
    (re.compile(r"\bhormuz\b", re.I), (25, 54.8, 27.6, 57.6)),
    (re.compile(r"\bgulf of oman\b", re.I), (22, 56, 26.4, 62)),
    (re.compile(r"\b(?:arabian|persian) gulf\b", re.I), (23.5, 47.5, 30.7, 56.7)),
    (re.compile(r"\bbab[ -]?(?:el|al)[ -]man[dt]\w+", re.I), (11.3, 42, 14.2, 44.8)),
    (re.compile(r"\bred sea\b", re.I), (12.2, 32.2, 30.2, 44)),
    (re.compile(r"\bgulf of aden\b", re.I), (10.2, 42.8, 16, 55)),
    (re.compile(r"\barabian sea\b", re.I), (5, 50, 26, 75)),
    (re.compile(r"\b(?:indian ocean|somali\w*)\b", re.I), (-12, 39, 16, 80)),
)


def ukmto_position(record):
    """The [longitude, latitude] UKMTO gives, to about 100 m, or None when it is missing or not in the sea the notice names."""
    lat, lon = record.get("locationLatitude"), record.get("locationLongitude")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in (lat, lon)):
        return None
    box = next((box for sea, box in UKMTO_SEAS if sea.search(str(record.get("place") or ""))), None)
    if not box or not (box[0] <= lat <= box[2] and box[1] <= lon <= box[3]):
        return None
    return [round(lon, 3), round(lat, 3)]


def ukmto_rows():
    documents = json.loads(fetch(UKMTO_FEED, timeout=12))
    if not isinstance(documents, list) or not any(isinstance(r,dict) and r.get("sitecoreId") and r.get("utcDateCreated") for r in documents):
        raise ValueError("No incident records in the source response")
    rows = []
    for record in documents:
        if not isinstance(record,dict):
            continue
        number = record.get("incidentNumber")
        key = str(record.get("sitecoreId") or "")
        created = to_utc(record.get("utcDateCreated"))
        place = clean(record.get("place"), 85)
        kind = clean(record.get("incidentTypeName"), 55)
        if not (number and key and created and place and kind) or record.get("incidentIssuer") != "UKMTO":
            continue
        details = " ".join(clean(record.get("otherDetails"), 300).split()[:22])
        warning = re.search(r"UKMTO WARNING (\d{1,3}-\d{2})", details, re.I)
        shown_number = f" #{number}" if isinstance(number,int) and 0 < number < 1000 else f" {warning[1]}" if warning else ""
        title = f"UKMTO{shown_number} · {kind} · {place}"
        url = UKMTO + "#" + key
        row = article("ukmto", title, url, iso(created), details, record="ukmto:"+key)
        if row:
            row["id"] = changed_key("ukmto", key)
            row["url"] = url
            row["clockLabel"] = "Notice record created"
            observed = to_utc(record.get("utcDateOfIncident"))
            row["eventAt"] = iso(observed) if observed else None
            if position := ukmto_position(record):
                row["position"] = position
            if shown_number:
                # UKMTO reissues a notice under the same number when it adds detail; each issue gets a new record key.
                row["notice"] = f"ukmto:{shown_number.strip(' #')}:{created.year}"
                row["noticeFacts"] = {"type": kind, "place": place, "incidentAt": row["eventAt"], "text": details}
            rows.append(row)
    return rows


def rss_rows(source, body):
    entries = parse(body)
    if not entries:
        raise ValueError("Feed contains no entries")
    rows = []
    dated = False
    for entry in entries[:45]:
        title = clean(entry.get("title"), 280)
        published = to_utc(entry.get("date"))
        if published is None:
            continue
        dated = True
        if ROUNDUP.search(title):
            continue
        raw = entry.get("desc") or ""
        summary = clean_summary(raw, title, 300)
        row = article(source, title, entry.get("link", ""), iso(published), summary)
        if row:
            row["origin"] = reporting_origin(row["publisher"], clean(raw, 240)) or row["origin"]
            rows.append(row)
    if not dated:
        raise ValueError("Feed contains no usable publication dates")
    return rows


def words(title):
    text = re.sub(r"\b(?:ships?|vessels?|tankers?)\b", " vessel ", title, flags=re.I)
    text = re.sub(r"\b(?:strikes?|struck|hit|hits|attacks?|attacked)\b", " attack ", text, flags=re.I)
    text = re.sub(r"\b(?:the|with|from|after|report\w*|says|about|into|their|gulf|today)\b", " ", text, flags=re.I)
    return set(re.findall(r"[^\W\d_]{4,}", text.lower()))


def report_matches(a, b):
    if a["scope"] != b["scope"]:
        return False
    if a["id"] == b["id"]:
        return True
    if a.get("notice") and a.get("notice") == b.get("notice"):
        return True
    if a.get("recordId") and b.get("recordId"):
        return a["recordId"] == b["recordId"]
    if abs(to_utc(a["publishedAt"]) - to_utc(b["publishedAt"])) > CLUSTER_WINDOW:
        return False
    left, right = words(a["title"]), words(b["title"])
    shared = len(left & right)
    return shared >= 4 and shared / len(left | right) >= 0.55


def reviewed_report(row):
    if row["url"] == MINE_LIVE_BLOG and row["title"].casefold() != MINE_LIVE_HEADLINE.casefold():
        return None
    return REVIEWED_REPORTS.get(row["url"])


def report_score(row):
    return (row["kind"] == "official", row["language"] == "en", bool(row["origin"]), row["publishedAt"])


def assessment(scope, lead, evidence_key):
    # The base brief attributes its facts directly and works without a model.
    # Curated or model-assisted editions can be keyed to the same evidence.
    copy = MATERIAL[scope]
    return {
        "method": "source-brief",
        "evidenceVersion": evidence_key,
        "what": {"text": lead["title"], "refs": [lead["id"]]},
        "why": {"text": copy["impact"], "refs": [lead["id"]]},
        "watch": {"text": copy["watch"], "refs": []},
    }


NOTICE_FIELDS = (("type", "incident type"), ("place", "location"), ("incidentAt", "incident time"), ("text", "notice text"))


def notice_revisions(rows):
    """One history for a notice reissued under the same number: each later issue says what it added or changed."""
    issues = sorted((row for row in rows if row.get("notice") and row.get("noticeFacts")),
                    key=lambda row: to_utc(row["publishedAt"]))
    if len({row["recordId"] for row in issues}) < 2:
        return []
    history, before = [], None
    for row in issues:
        facts = row["noticeFacts"]
        if before is None:
            history.append({"id": row["id"], "at": row["publishedAt"], "change": "First issued", "changed": []})
        else:
            changed = [label for key, label in NOTICE_FIELDS if (facts.get(key) or "") != (before.get(key) or "")]
            history.append({"id": row["id"], "at": row["publishedAt"], "changed": changed,
                            "change": ("Revised: " + ", ".join(changed) + " updated") if changed
                            else "Reissued with no visible change to type, location, incident time or text"})
        before = facts
    return history


def build_events(articles, previous, now):
    article_order = sorted(articles, key=lambda row: to_utc(row["publishedAt"]), reverse=True)
    prior_by_article = {
        (row["id"], reviewed_report(row)): event for event in previous for row in event["reports"]
    }
    reviewed = defaultdict(list)
    groups = []
    for row in article_order:
        if match := reviewed_report(row):
            # The direct article credits Reuters, even when the RSS excerpt omits the byline.
            if row["url"] == MINE_WIRE:
                row = {**row, "origin": "Reuters"}
            reviewed[row["scope"], match].append(row)
            continue
        found = next((group for group in groups if report_matches(row, group[0])
                      and all(report_matches(row, member) for member in group if member.get("recordId"))), None)
        if found is None:
            groups.append([row])
        else:
            found.append(row)
    used = set()
    events = []
    for rows in [*reviewed.values(), *groups]:
        scope = rows[0]["scope"]
        anchors, anchor = rows, rows[-1]
        reviewed_group = reviewed_report(rows[0])
        if reviewed_group:
            # Prefer the original official event if both it and a duplicate already have IDs.
            anchors = sorted(rows, key=lambda row: (row["kind"] != "official", to_utc(row["publishedAt"])))
            anchor = anchors[0]
        prior_events = [
            event for row in anchors
            if (event := prior_by_article.get((row["id"], reviewed_group)))
            and event["scope"] == scope and event["id"] not in used
        ]
        prior = next(iter(prior_events), None)
        if prior:
            eid = prior["id"]
        elif anchor["url"] == MINE_LIVE_BLOG and not reviewed_report(anchor):
            eid = changed_key(scope, anchor["id"], anchor["title"])
        else:
            eid = changed_key(scope, anchor["id"])
        if eid in used:
            # A newly split group can contain the original ID's anchor article.
            eid = changed_key(scope, "split", [row["id"] for row in rows])
        used.add(eid)
        lead = max(rows, key=report_score)
        origins = sorted({row["origin"] for row in rows if row["origin"]})
        publishers = {row["publisher"] for row in rows}
        # Syndicated copies share origin even if their headlines are phrased differently.
        # Without a known origin we can show additional reports without inferring independence.
        has_mine_wire = any(row["url"] == MINE_WIRE for row in rows)
        # The reviewed live-blog headline repeats the same attributed claim.
        material_rows = [row for row in rows if not (has_mine_wire and row["url"] == MINE_LIVE_BLOG)]
        unique_records = {}
        for row in reversed(material_rows):
            origin = row["origin"] or row["publisher"]
            unique_records.setdefault(origin, (origin, " ".join(sorted(words(row["title"]))),
                                                 row["excerpt"] if row["kind"] == "official" else ""))
        material = sorted(unique_records.values())
        evidence_key = changed_key(scope, material)
        same = prior and prior["evidenceVersion"] == evidence_key
        if same:
            lead = next((row for row in rows if row["id"]==prior["leadId"]), lead)
        latest = max((r["publishedAt"] for r in rows), key=to_utc)
        latest_material = material_rows[0]["publishedAt"]
        moment = iso(now)
        first_seen = prior["firstSeenAt"] if prior else moment
        if reviewed_group and prior_events:
            first_seen = min((event["firstSeenAt"] for event in prior_events), key=to_utc)
        event = {
            "id": eid, "scope": scope, "title": lead["title"], "leadId": lead["id"],
            "firstSeenAt": first_seen,
            "updatedAt": prior["updatedAt"] if same else moment,
            "publishedAt": lead["publishedAt"], "precision": lead["precision"],
            "clockLabel": lead.get("clockLabel","Published"),
            "latestReportAt": latest,
            "materialReportAt": prior.get("materialReportAt",prior["latestReportAt"]) if same else latest_material,
            "evidenceVersion": evidence_key, "reports": rows,
            "origins": origins,
            "status": "official" if any(r["kind"] == "official" for r in rows) else
                      "corroborated" if len(origins) >= 2 else
                      "multiple" if len(publishers) >= 2 else "single",
            "insight": prior["insight"] if same else {**assessment(scope, lead, evidence_key), "generatedAt": moment},
        }
        if revisions := notice_revisions(rows):
            event["revisions"] = revisions
        # A replaced lead can cite a different report from the same origin.
        # Preserve the prior brief only while all of its source refs still resolve.
        available = {row["id"] for row in rows}
        if any(ref not in available for field in ("what", "why", "watch") for ref in event["insight"][field]["refs"]):
            event["insight"] = {**assessment(scope, lead, evidence_key), "generatedAt": moment}
        events.append(event)
    events.sort(key=lambda event: (to_utc(event["materialReportAt"]), event["status"] == "official"), reverse=True)
    return events


def load_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with temp:
            json.dump(data, temp, ensure_ascii=False, separators=(",", ":"))
            temp.write("\n")
        os.chmod(temp.name, 0o644)
        os.replace(temp.name, path)
    finally:
        if os.path.exists(temp.name):
            os.unlink(temp.name)


def fetch_source(key, previous):
    publisher, url, scopes, official = SOURCES[key]
    now = iso(datetime.now(timezone.utc))
    metadata = {"name": publisher, "url": url, "scopes": scopes,
                "kind": "official" if official else "report", "checkedAt": now}
    try:
        if key == "ukmto":
            rows = ukmto_rows()
        else:
            body = fetch(OFAC_LIST if key == "ofac" else url, timeout=25 if key == "ofac" else 12)
            rows = ofac_rows(body.decode("utf-8")) if key == "ofac" else rss_rows(key, body)
        return {**metadata, "status": "ok", "lastSuccessAt": now, "rows": rows}
    except (ValueError, RuntimeError, OSError, ET.ParseError, EOFError, zlib.error, http.client.HTTPException) as error:
        print(f"{key}: {type(error).__name__}: {str(error)[:180]}", file=sys.stderr)
        return {**metadata, "status": "retained" if previous.get("lastSuccessAt") else "unavailable",
                "lastSuccessAt": previous.get("lastSuccessAt"), "rows": previous.get("rows", [])}


def collect_snapshot(snapshot_path, *, now=None, broad=None):
    now = now or datetime.now(timezone.utc)
    previous = load_json(snapshot_path)
    holds = held_news_urls()
    before = [event for event in previous.get("events", []) if all(news_url_allowed(row, holds) for row in event["reports"])]
    carried = defaultdict(list)
    for event in before:
        for row in event["reports"]:
            if row.get("kind") == "official" or not re.search(r"designat", row["title"], re.I) and not ELSEWHERE.search(row["title"]) \
                    or classify(row["title"], row.get("excerpt") or ""):   # kept under an earlier rule, and off the topic by this one
                carried[row["source"]].append(row)
    older_status = previous.get("sources", {})

    def run(key):
        return key, fetch_source(key, {**older_status.get(key, {}), "rows": carried[key]})

    with ThreadPoolExecutor(max_workers=8) as executor:
        source_data = dict(executor.map(run, SOURCES))
    records = {}
    active_sources = set(source_data)
    for key in active_sources:
        for row in carried[key]:
            records[row["id"]] = row
    for info in source_data.values():
        for row in info.pop("rows"):
            old = records.get(row["id"], {})
            if old and reviewed_report(old) != reviewed_report(row):
                old = {}
            records[row["id"]] = {**row, "firstSeenAt": old.get("firstSeenAt", iso(now))}
    valid = [row for row in records.values()
             if news_url_allowed(row, holds) and now - WINDOW <= to_utc(row["publishedAt"]) <= now + HOUR]
    events = build_events(valid, before, now)
    snapshot = {
        "version": 1, "checkedAt": iso(now), "curatedOnly": bool(holds), "sources": source_data, "events": events,
        "shadow": held_shadow(previous.get("shadow", {}), holds) if holds else shadow_run(previous.get("shadow", {}), events, source_data, now, broad),
    }
    write_json(snapshot_path, snapshot)
    print(f"{sum(x['status'] == 'ok' for x in source_data.values())}/{len(SOURCES)} sources reached, {len(events)} events")
    return snapshot


def held_shadow(shadow, holds):
    """The shadow run is not advanced during a hold, but it must not keep records that cite a held URL."""
    records = shadow.get("priorityRecords")
    if not isinstance(records, dict):
        return shadow
    kept = {key: row for key, row in records.items() if news_url_allowed(row, holds)}
    return shadow if len(kept) == len(records) else {**shadow, "priorityRecords": kept}


def source_link(url):
    return url if isinstance(url,str) and url.startswith(UKMTO+"#") else canonical_url(url)


def shadow_run(previous, events, sources, now, broad=None):
    milestone = previous.get("startedAt") or iso(now)
    if previous.get("finishedAt"):
        return previous
    if broad is None:
        broad = load_json(ROOT / "data" / "feed.json")
    baseline = {source_link(row.get("url","")) for row in broad.get("items", [])}
    official = {row["id"]: row for event in events for row in event["reports"]
                if row["kind"] == "official" and row.get("firstSeenAt")
                and to_utc(row["firstSeenAt"]) > to_utc(milestone)}
    observed = {**previous.get("priorityRecords", {})}
    for key, row in official.items():
        result = observed.get(key, {})
        observed[key] = {**result, "url": row["url"], "publishedAt": row["publishedAt"],
                         "firstSeenAt": row["firstSeenAt"],
                         "seenInBroad": result.get("seenInBroad", False) or source_link(row["url"]) in baseline,
                         "precision": row["precision"], "clockLabel": row.get("clockLabel","Published")}
    finished = now - to_utc(milestone) >= WINDOW
    return {
        "startedAt": milestone, "finishedAt": iso(now) if finished else None,
        "runs": previous.get("runs", 0) + 1,
        "completeRuns": previous.get("completeRuns", 0) + int(all(x["status"] == "ok" for x in sources.values())),
        "priorityRecords": observed, "baselineCheckedAt": broad.get("lastSuccessfulCheck"),
        "note": "Exact primary-link overlap with the broad snapshot. Independently observed availability and duplicate labels require review.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "situation.json")
    args = parser.parse_args()
    collect_snapshot(args.output)


if __name__ == "__main__":
    main()
