"""Conservative publication of source-attributed updates from the publisher's own feed."""

import hashlib
from collections import Counter
import json
import re
from urllib.parse import urlsplit

SCHEMA = 2
WORDS = re.compile(r"[a-z0-9]+", re.I)
STOP = frozenset("""
about after against again amid and are before between could from government had has have
into its may more new officials over report reports said says since some than that the their
there these they this through under was were what when which while who will with would
""".split())
# Use only publisher-provided description fields from known direct feed domains. Permissions
# here cover short feed excerpts, never full-article collection, translation or republication.
FEED_EXCERPT_HOSTS = frozenset("""
apnews.com reuters.com aljazeera.com thenationalnews.com arabnews.com
middleeasteye.net middleeastmonitor.com jpost.com timesofisrael.com
dohanews.co omannews.gov.om ukmto.org centcom.mil mofa.gov.ae wam.ae
un.org unctad.org iaea.org imf.org eia.gov iea.org
""".split())
SENSITIVE = re.compile(
    r"\b(?:den(?:y|ies|ied|ial)|not|never|no|killed|death(?:s| toll)?|casualt\w*|injur\w*|"
    r"alleg\w*|claim\w*|votes?|voted|voting|enact\w*|sworn|signed into law|implement\w*|blockad\w*)\b", re.I
)
LIVE = re.compile(r"/live(?:/|$)|(?:^|[/_-])live[-_]?(?:blogs?|updates?)(?=[/_-]|$)", re.I)
FURNITURE = re.compile(r"subscribe|newsletter|read more|click here|all rights reserved|^watch\b|https?://", re.I)
DIGITS = re.compile(r"\b\d+(?:[.,]\d+)*\b")
HASH_FIELDS = ("title", "summary", "t", "source", "reportingOrigin", "label", "language", "development")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                          .encode("utf-8")).hexdigest()


def terms(value):
    return {re.sub(r"(?:ed|s)$", "", w) if len(w) > 5 else w
            for w in WORDS.findall(value.lower()) if len(w) > 2 and w not in STOP and not w.isdecimal()}


def extract_update(row):
    title, text = str(row.get("title") or ""), str(row.get("summary") or "").strip()
    host = urlsplit(row["url"]).hostname or ""
    if not any(host == h or host.endswith("." + h) for h in FEED_EXCERPT_HOSTS):
        return "", "publisher-policy"
    if "via Google News" in row.get("source", "") or row.get("label") in {"aggregator", "state", "partisan", "analysis"}:
        return "", "source-class"
    if LIVE.search(urlsplit(row["url"]).path) or FURNITURE.search(text):
        return "", "rolling-or-boilerplate"
    if re.search(r"[\u0590-\u08ff]", title + text) or row.get("language", "en") not in ("en", ""):
        return "", "translation-review"
    # Select a complete sentence, keeping its wording and attribution intact.
    sentence = re.split(r"(?<=[!?])\s+|(?<=\.)\s+(?=[A-Z])", text, maxsplit=1)[0]
    if not sentence.endswith((".", "!", "?")) or sentence.endswith(("...", "…")) or len(sentence.split()) not in range(8, 26):
        return "", "no-permitted-complete-span"
    anchors, span = terms(title), terms(sentence)
    shared = anchors & span
    if len(shared) < 3 or len(shared) * 2 < len(anchors) or len(span - anchors) < 3:
        return "", "weak-alignment-or-repetition"
    if SENSITIVE.search(title + " " + sentence):
        return "", "scoped-review"
    # Identical quantitative phrases preserve units and precision. Require a period for market moves.
    quantities = lambda value: Counter(re.findall(r"\d+(?:[.,]\d+)*(?:%|\s+(?:percent|million|billion|barrels?|USD))?", value, re.I))
    if DIGITS.search(title + " " + sentence):
        market = re.search(r"\b(?:brent|wti|crude oil)\b", title, re.I)
        period = re.search(r"\b(?:session|settlement|close|week|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b", sentence, re.I)
        if not (market and market.group().lower() in sentence.lower() and period and quantities(title) == quantities(sentence)):
            return "", "numeric-review"
    return sentence, ""


def prepare(items, events, previous_items=(), previous_events=(), checked_at=""):
    old_sources = {r.get("url"): r for r in previous_items if r.get("sourceVersion")}
    by_event = {}
    revisions = {r.get("key"): r for r in previous_events if r.get("evidenceRevision")}
    for row in items:
        url = row.get("url")
        if not url:
            continue
        source_id = digest(url)
        version = digest([SCHEMA, source_id, {k: row.get(k) for k in HASH_FIELDS}])
        previous = old_sources.get(url)
        row["sourceVersion"] = version
        row["sourceId"] = source_id
        row.pop("approvedUpdate", None)
        if previous and previous["sourceVersion"] != version:
            row["correction"] = {"previousVersion": previous["sourceVersion"], "at": checked_at}
        elif previous and previous.get("correction"):
            row["correction"] = previous["correction"]
        else:
            row.pop("correction", None)
        update, _ = extract_update(row)
        if update:
            row["approvedUpdate"] = {
                "version": SCHEMA, "claimId": digest([version, update]), "sourceId": source_id,
                "sourceVersion": version, "kind": "publisher-excerpt", "text": update,
            }
        if row.get("eventKey"):
            by_event.setdefault(row["eventKey"], []).append(row)

    for event in events:
        key = event["key"]
        rows = by_event.get(key, [])
        sources = sorted((r["sourceId"], r["sourceVersion"]) for r in rows)
        prior = revisions.get(key)
        if not prior:
            # Re-clustering can change the root URL. Only inherit from a uniquely overlapping prior event.
            current = {source_id for source_id, _ in sources}
            matches = [p for p in revisions.values()
                       if len(current & {s[0] for s in p["evidenceSources"]}) * 2 > len(current)]
            prior = matches[0] if len(matches) == 1 else None
        event_id = (prior or {}).get("eventId", key)
        event["eventId"] = event_id
        event["aliases"] = sorted(({key} | set((prior or {}).get("aliases", []))) - {event_id})
        event["evidenceSources"] = sources
        stage = (event.get("development") or {}).get("stage", "")
        event["evidenceRevision"] = digest([SCHEMA, event_id, stage, event.get("origin"), sources])
        # Syndicated copies and disappearing rolling reports do not advance reading state.
        claims = [r for r in rows if r.get("approvedUpdate") or r.get("correction")]
        contributions = {}
        for row in claims:
            origin = row.get("reportingOrigin") or row.get("source") or row["url"]
            key = (origin, row.get("title"))
            contributions.setdefault(key, row)
        material = [max(contributions.values(), key=lambda r: r.get("t", ""))] if contributions else []
        event["materialRevision"] = digest([stage, sorted(
            (r.get("reportingOrigin") or r.get("source"), r["title"],
             (r.get("approvedUpdate") or {}).get("text"), r.get("correction")) for r in material)])
        for row in rows:
            row["eventId"] = event_id
            row["evidenceRevision"] = event["evidenceRevision"]
