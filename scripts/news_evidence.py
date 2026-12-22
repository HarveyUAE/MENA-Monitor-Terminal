"""Conservative publication of source-attributed updates from the publisher's own feed."""

import hashlib
from collections import Counter
import json
import re
import unicodedata
from urllib.parse import urlsplit

from digest_quality import conflict
from maritime_incidents import summary_matches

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
saudigazette.com.sa syrianobserver.com kurdistan24.net
theguardian.com naharnet.com egyptindependent.com jordannews.jo syriadirect.org
apnews.com reuters.com aljazeera.com thenationalnews.com arabnews.com
middleeasteye.net middleeastmonitor.com jpost.com timesofisrael.com
dohanews.co omannews.gov.om ukmto.org centcom.mil mofa.gov.ae wam.ae
un.org unctad.org iaea.org imf.org eia.gov iea.org
newarab.com gulfnews.com khaleejtimes.com dailynewsegypt.com libyaherald.com
bbc.co.uk bbc.com france24.com maritime-executive.com gcaptain.com dabangasudan.org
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


def terms_key(value):
    return " ".join(sorted(terms(value)))


# Match grammatical variants only in the alignment check. Keep original
# wording for conflict checks, review bindings, displayed text and citations.
_VARIANTS = {
    form: base for base, forms in {
        "protest": "protests protesting protested protesters protester",
        "arrest": "arrests arrested arresting",
        "inherit": "inherits inheriting inherited",
        "inspect": "inspections inspection inspecting inspected",
        "rally": "rallies rallied rallying",
        "israel": "israelis israeli",
        "syria": "syrian syrians",
        "iran": "iranian iranians",
        "palestine": "palestinian palestinians",
        "gaza": "gazans gazan",
        "pessimism": "pessimistic",
        "houthi": "houthis",
    }.items() for form in forms.split()
}


def alignment_terms(value):
    value = re.sub(r"\bFM\b", "foreign minister", value)
    value = re.sub(r"\bPM\b", "prime minister", value)
    return terms(WORDS.sub(lambda m: _VARIANTS.get(m[0].lower(), m[0]), value))


def extract_update(row):
    title, text = str(row.get("title") or ""), str(row.get("summary") or "").strip()
    link = urlsplit(row["url"])
    if link.scheme != "https" or link.username or link.password or row.get("contentOnly"):
        return "", "publisher-policy"
    host = link.hostname or ""
    if not any(host == h or host.endswith("." + h) for h in FEED_EXCERPT_HOSTS):
        return "", "publisher-policy"
    if "via Google News" in row.get("source", "") or row.get("label") in {"aggregator", "state", "partisan", "analysis"}:
        return "", "source-class"
    if LIVE.search(urlsplit(row["url"]).path) or FURNITURE.search(text):
        return "", "rolling-or-boilerplate"
    if re.search(r"[\u0590-\u08ff]", title + text) or row.get("language", "en") not in ("en", ""):
        return "", "translation-review"
    # Prefer a complete sentence. A narrower opening-clause rule follows.
    sentence = re.split(r"(?<=[!?])\s+|(?<=\.)\s+(?=[A-Z])", text, maxsplit=1)[0]
    if not summary_matches(title, sentence):
        return "", "conflicting-incident-location"
    # A short exact opening clause may precede supplementary detail. Never
    # remove qualifications, competing accounts or a trailing attribution.
    if len(sentence.split()) > 25 and sentence.endswith(".") and not sentence.endswith("..."):
        parts = re.split(r", (?=which |including |on the \d+(?:st|nd|rd|th) day |demanding )", sentence, maxsplit=1)
        if len(parts) == 2 and len(parts[0].split()) <= 25:
            prefix, tail = parts
            if (not re.search(r"""["“”‘’()\[\]]""", tail)
                    and not re.search(r"\b(?:but|unless|except|however|if|despite|although|according|said|says|reported|denied|could|might|would|may|instead|pending|subject to|only|yet|allegedly|reportedly|false|unverified|incorrect|unconfirmed|disput\w*|retract\w*|refut\w*|reject\w*|cancel\w*|withdraw\w*|wrong|mislead\w*|contradict\w*|qualif\w*|warn\w*|clarif\w*|revers\w*|deni\w*|says|told|announced|insist\w*|contested|proposed|suggest\w*|plan\w*|seem\w*)\b", tail, re.I)
                    and not SENSITIVE.search(tail) and not DIGITS.search(tail)
                    and not conflict(title, sentence) and not conflict(prefix, tail)
                    and re.search(r"\b(?:has|have|had|was|were|is|are|[a-z]{4,}ed)\b", prefix, re.I)
                    and prefix.count("(") == prefix.count(")") and not re.search('[“”"]',prefix)):
                result, reason = extract_update(dict(row, summary=prefix + "."))
                if result and result == prefix + ".":
                    return prefix + "…", ""
    if not sentence.endswith((".", "!", "?")) or sentence.endswith(("...", "…")) or len(sentence.split()) not in range(8, 26):
        return "", "no-permitted-complete-span"
    if re.search(r"(?:^|\s)=[a-z]|[<>]|\ufffd", sentence, re.I):
        return "", "broken-text"
    # Some RSS leads concatenate several unrelated updates in one sentence.
    other = re.split(r"\b(?:as|while|meanwhile|and)\s+(?=[A-Z])", sentence)
    if len(other) >= 3 and sum(bool(terms(title) & terms(part)) for part in other[1:]) == 0:
        return "", "multiple-subjects"
    anchors, span = terms(title), terms(sentence)
    original = anchors & span
    # Variant-only overlap can conflate unrelated demonstrations or officials.
    # Require literal corroboration and exclude numeric claims from expansion.
    literal = original & set(WORDS.findall(title.lower())) & set(WORDS.findall(sentence.lower()))
    if literal and not re.search(r"\d", title + sentence):
        expanded, detail = alignment_terms(title), alignment_terms(sentence)
        if len(expanded & detail) >= 3 and len(expanded & detail) > len(original):
            anchors, span = expanded, detail
    shared = anchors & span
    # A short headline often omits the reporting detail. Require two specific anchors
    # and at least three new terms even if the description uses different wording.
    specific = shared - {"gulf", "middle", "east", "war", "regional", "minister", "president",
                         "news", "latest", "day", "week", "year", "report", "amid", "country"}
    aligned = len(shared) >= 3 and len(shared) * 3 >= len(anchors)
    if len(specific) < 2 or not (aligned or len(shared) * 2 >= len(anchors)) or len(span - anchors) < 3:
        return "", "weak-alignment-or-repetition"
    if re.search(r"\b(?:live|roundup)\b", title, re.I) or re.search(
            r"\b(?:Mr|Ms|Mrs|Dr|Prof|Gen|Maj|Col|Capt|Sen|Rep|St|[A-Z])\.$", sentence):
        return "", "rolling-or-boilerplate"
    # An overlapping subject cannot rescue a contradictory action or timeframe.
    if conflict(title, sentence):
        return "", "conflicting-action"
    if SENSITIVE.search(title + " " + sentence):
        return "", "scoped-review"
    # Identical quantitative phrases preserve units and precision. Require a period for market moves.
    quantities = lambda value: Counter(re.findall(r"\d+(?:[.,]\d+)*(?:%|\s+(?:percent|million|billion|barrels?|USD))?", value, re.I))
    if re.search(r"\b\d+(?:st|nd|rd|th)\b", title + " " + sentence, re.I):
        return "", "numeric-review"
    if DIGITS.search(title + " " + sentence):
        market = re.search(r"\b(?:brent|wti|crude oil)\b", title, re.I)
        period = re.search(r"\b(?:session|settlement|close|week|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b", sentence, re.I)
        rising = r"\b(?:rose|ris(?:e|es|ing)|gain\w*|climb\w*|jump\w*|up)\b"
        falling = r"\b(?:fell|fall\w*|drops?|dropped|down|slid|slips?|slipped|declin\w*)\b"
        direction = lambda value: [pattern for pattern in (rising, falling) if re.search(pattern, value, re.I)]
        if not (market and market.group().lower() in sentence.lower() and period
                and quantities(title) == quantities(sentence) and len(direction(title)) == 1
                and direction(title) == direction(sentence)):
            return "", "numeric-review"
    return sentence, ""


def wire_source_version(row):
    return digest([SCHEMA, digest(row["url"]), {k: row.get(k) for k in HASH_FIELDS}])


def review_anchor_version(row):
    # Publication date remains part of the claim scope. A same-day RSS clock
    # bump alone does not change the editor's underlying evidence.
    fields = {key: row.get(key) for key in HASH_FIELDS if key != "t"}
    fields["publicationDay"] = str(row.get("t") or "")[:10]
    return digest(["review-anchor-v2", row["url"], fields])


def citations(row):
    return (row.get("approvedUpdate") or {}).get("citations") or [
        {"url": row["url"], "publisher": row.get("source", "Source"), "title": row.get("title", "")}]


def lead_identity(value):
    return " ".join(unicodedata.normalize("NFC", value or "").replace("’", "'").split()).casefold()


def prepare(items, events, previous_items=(), previous_events=(), checked_at="", reviews=None, blocked=()):
    old_sources = {r.get("url"): r for r in previous_items if r.get("sourceVersion")}
    by_event = {}
    event_leads = {event.get("key"): lead_identity(event.get("title")) for event in events}
    revisions = {r.get("key"): r for r in previous_events if r.get("evidenceRevision")}
    # Publishers sometimes reuse the live-blog introduction across unrelated headlines.
    excerpt_titles = {}
    for row in items:
        if row.get("summary"):
            excerpt_titles.setdefault(lead_identity(row["summary"]), set()).add(lead_identity(row.get("title")))
    for row in items:
        url = row.get("url")
        if not url:
            continue
        row.pop("eventId", None)
        row.pop("evidenceRevision", None)
        source_id = digest(url)
        anchor_version = wire_source_version(row)
        content_version = review_anchor_version(row)
        review = (reviews or {}).get(url)
        has_review = bool(review)
        if review:
            approved_leads = {lead_identity(title) for title in review["anchor"].get("leadTitles", [])}
            bound = review["anchor"]
            correct_version = (bound["contentVersion"] == content_version if "contentVersion" in bound
                               else bound.get("version") == anchor_version)
            if not correct_version or event_leads.get(row.get("eventKey")) not in approved_leads:
                review = None
        version = digest([anchor_version, review]) if review else anchor_version
        previous = old_sources.get(url)
        row["sourceVersion"] = version
        row["sourceId"] = source_id
        row.pop("approvedUpdate", None)
        if previous and review_anchor_version(previous) != content_version:
            row["correction"] = {"previousVersion": previous["sourceVersion"], "at": checked_at}
        elif previous and previous.get("correction"):
            row["correction"] = previous["correction"]
        else:
            row.pop("correction", None)
        update, _ = extract_update(row) if url not in blocked and not has_review else ("", "review-withheld")
        if update and len(excerpt_titles.get(lead_identity(row.get("summary")), ())) > 1:
            update = ""
        if review:
            public_refs = [{key: source[key] for key in ("url", "publisher", "title", "language", "access")}
                           for source in review["sources"]]
            row["approvedUpdate"] = {
                "version": SCHEMA, "claimId": digest([version, review["id"]]), "sourceId": source_id,
                "sourceVersion": version, "kind": "reviewed-claim", "text": review["text"],
                "status": review["status"], "stage": review["stage"], "scope": review["scope"],
                "reviewedAt": review["reviewedAt"], "reviewId": review["id"], "citations": public_refs,
                "expiresAt": review["expiresAt"],
                **({"reviewMethod": review["reviewMethod"]} if review.get("reviewMethod") else {}),
            }
        elif update:
            row["approvedUpdate"] = {
                "version": SCHEMA, "claimId": digest([version, update]), "sourceId": source_id,
                "sourceVersion": version, "kind": "publisher-excerpt", "text": update,
            }
        if row.get("eventKey"):
            by_event.setdefault(row["eventKey"], []).append(row)

    # A split must not transfer a bookmark, read cursor or alias to multiple children.
    live_keys = set(event_leads)
    used_ids = set()
    prior_sources = {key: {pair[0] for pair in prior.get("evidenceSources", [])}
                     for key, prior in revisions.items()}
    for event in events:
        key = event["key"]
        rows = by_event.get(key, [])
        sources = sorted((r["sourceId"], r["sourceVersion"]) for r in rows)
        prior = revisions.get(key)
        if not prior:
            # Re-clustering can change the root URL. Only inherit from a uniquely overlapping prior event.
            current = {source_id for source_id, _ in sources}
            matches = [p for k, p in revisions.items() if k not in live_keys
                       and len(current & prior_sources[k]) * 2 > max(len(current), len(prior_sources[k]))]
            prior = matches[0] if len(matches) == 1 else None
        event_id = (prior or {}).get("eventId", key)
        if event_id in used_ids or (event_id != key and event_id in live_keys):
            prior, event_id = None, key
        used_ids.add(event_id)
        event["eventId"] = event_id
        event["aliases"] = sorted(({key} | (set((prior or {}).get("aliases", [])) - live_keys)) - {event_id})
        event["evidenceSources"] = sources
        if event.get("firstSeenAt") and prior and prior.get("firstSeenAt"):
            event["firstSeenAt"] = min(event["firstSeenAt"], prior["firstSeenAt"])
        if "score" in event:
            event["peakScore"] = max(event["score"], (prior or {}).get("peakScore", 0))
            event["peakReports"] = max(len(sources), (prior or {}).get("peakReports", 0))
        stage = (event.get("development") or {}).get("stage", "")
        event["evidenceRevision"] = digest([SCHEMA, event_id, stage, event.get("origin"), sources])
        # Retain a bounded cursor so loss of an older rolling article is not a new development.
        current_markers = set()
        for row in rows:
            claim = row.get("approvedUpdate")
            if claim or row.get("correction"):
                current_markers.add(digest([terms_key(row.get("title", "")),
                    claim["text"] if claim else "", (row.get("correction") or {}).get("at")]))
        previous_markers = list((prior or {}).get("materialMarkers", ()))
        markers = [*previous_markers, *sorted(current_markers - set(previous_markers))][-24:]
        event["materialMarkers"] = markers
        event["materialRevision"] = digest([stage, markers])
        for row in rows:
            row["eventId"] = event_id
            row["evidenceRevision"] = event["evidenceRevision"]


def scoped_updates(items, events, cutoff, limit=8, tags=None):
    """Select one attributable update per event and drop exact repeated statements."""
    by_key = {}
    for row in items:
        if row.get("approvedUpdate") and row.get("t", "") >= cutoff and (tags is None or row.get("tag") in tags):
            by_key.setdefault(row.get("eventKey"), []).append(row)
    selected, statements = [], set()
    for event in events:
        if event.get("digestEligible") is False:
            continue
        for row in sorted(by_key.get(event.get("key"), []), key=lambda item: (item["approvedUpdate"]["kind"] == "reviewed-claim", item["t"]), reverse=True):
            claim = row["approvedUpdate"]
            # A Signal alert alone never authorises an automated summary.
            if claim["kind"] == "publisher-excerpt" and (
                    (event.get("evidence") or {}).get("partisanOnly")
                    or row.get("label") in {"partisan", "state", "social", "osint"}):
                continue
            if (claim["kind"] == "publisher-excerpt" and event.get("title")
                    and lead_identity(row["title"]) != lead_identity(event["title"])):
                continue
            if claim["text"] in statements:
                continue
            selected.append(row)
            statements.add(claim["text"])
            break
        if len(selected) == limit:
            break
    return selected


def publisher_previews(items, excluded):
    """Short attributed feed text only. These are never claims or AI inputs."""
    titles = {}
    for row in items:
        text = row.get("snippet") or row.get("summary")
        if text:
            titles.setdefault(lead_identity(text[:200]), set()).add(lead_identity(row["title"]))
    output = {}
    for row in items:
        text = row.get("snippet") or row.get("summary") or ""
        title = row["title"]
        if (not row.get("sourceId") or not row.get("sourceVersion") or row.get("approvedUpdate")
                or row.get("contentOnly") or row.get("url") in excluded
                or row.get("label") in {"aggregator", "state", "partisan"}
                or "via Google News" in row.get("source", "") or not row["url"].startswith("https://")
                or LIVE.search(urlsplit(row["url"]).path) or len(text) < 40
                or len(titles[lead_identity(text[:200])]) != 1 or FURNITURE.search(text)
                or re.search(r"[<>\ufffd\u0590-\u08ff]|^\[|\b(?:read full|the post .* appeared first)\b", text, re.I)):
            continue
        preview = text if len(text) <= 200 else text[:199].rsplit(" ", 1)[0] + "…"
        if len(text) > 200:
            tail = text[len(preview)-1:]
            if SENSITIVE.search(tail) or re.search(r"\b(?:but|unless|however|according|allegedly|reportedly|except|despite|though|disputed|unconfirmed|instead|said|says)\b", tail, re.I):
                continue
        anchors, detail = alignment_terms(title), alignment_terms(preview)
        if (len(anchors & detail) < 2 or len(detail - anchors) < 3 or conflict(title, text)
                or not summary_matches(title, text)):
            continue
        output[row["sourceId"]] = [row["sourceVersion"], title, preview]
    return output
