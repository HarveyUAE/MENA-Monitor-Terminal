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


def _continuity(by_event, revisions, previous_items):
    """Assign a prior identity at most once, before any score-ordered row can claim its key."""
    # Keep identities through a dip below the ranked-event cutoff while the
    # original source is still visible. Never reconstruct missing assessments.
    old_rows = {}
    for row in previous_items:
        if row.get("eventKey") and row.get("sourceId") and row.get("sourceVersion") and row.get("eventId"):
            old_rows.setdefault(row["eventKey"], []).append(row)
    for key, rows in old_rows.items():
        if key not in revisions and len({r["eventId"] for r in rows}) == 1:
            revisions[key] = {"key": key, "eventId": rows[0]["eventId"],
                              "evidenceSources": [(r["sourceId"], r["sourceVersion"]) for r in rows]}

    prior_sets = {k: {s for s, _ in p["evidenceSources"]} for k, p in revisions.items() if p.get("evidenceSources")}
    current = {k: {r["sourceId"] for r in rows} for k, rows in by_event.items()}
    owners = {s: k for k, ids in current.items() for s in ids}
    # A rolling URL can be repurposed for a different headline. It supplies
    # continuity only when there is still a shared subject or explicit correction.
    by_source = {r["sourceId"]: r for rows in by_event.values() for r in rows}
    for rows in old_rows.values():
        for old in rows:
            sid = old["sourceId"]
            if sid not in by_source:
                continue
            before, after = old.get("title", ""), by_source[sid].get("title", "")
            if (before and after and lead_identity(before) != lead_identity(after)
                    and not terms(before).intersection(terms(after))
                    and not re.match(r"^(?:correction|retraction)[: ]", after, re.I)):
                owners.pop(sid, None)
    candidates = {}
    parent_count = Counter()
    for k, ids in prior_sets.items():
        overlaps = Counter(owners[s] for s in ids if s in owners)
        parent_count.update(overlaps.keys())
        if not overlaps:
            continue
        # A split follows the prior lead only if one surviving report still
        # carries that exact headline. Otherwise require a strict majority.
        title = lead_identity(revisions[k].get("title"))
        anchors = {r["sourceId"] for r in old_rows.get(k, ()) if title and lead_identity(r.get("title")) == title}
        leads = {child for child in overlaps if any(r["sourceId"] in anchors and
                 lead_identity(r.get("title")) == title for r in by_event[child])}
        if len(overlaps) > 1 and len(leads) == 1:
            child = next(iter(leads))
        else:
            child = max(overlaps, key=overlaps.get)
            if len(overlaps) > 1 and overlaps[child] * 2 <= len(ids):
                # Legacy snapshots without lead metadata still have their
                # URL-derived root. Preserve that child alone on an even split.
                if title or k not in overlaps:
                    continue
                child = k
        if child != k and child not in leads and overlaps[child] * 2 <= max(len(ids), len(current[child])):
            continue
        candidates.setdefault(child, []).append(k)

    inherited = {}
    for child, parents in candidates.items():
        # An equal merge has no single owner. A dominant parent may keep its
        # identity, but never mix the parents' annotations, peaks or aliases.
        if parent_count[child] > 1:
            parents = [p for p in parents if sum(owners.get(s) == child for s in prior_sets[p]) * 2 > len(current[child])]
        if len(parents) == 1:
            inherited[child] = revisions[parents[0]]
    counts = Counter(p.get("eventId", p["key"]) for p in inherited.values())
    return {k: p for k, p in inherited.items() if counts[p.get("eventId", p["key"])] == 1}


def _assign_keys(by_event, events, revisions, inherited, previous_items):
    # The reader accepts both root keys and durable IDs. A recycled root must
    # not shadow another event's durable URL in either lookup order.
    reserved = {p.get("eventId", k) for k, p in revisions.items()}
    routes = {r for p in revisions.values() for r in [p["key"], *p.get("aliases", [])]}
    # Keep the previous allocation for each displaced root with its sources.
    # A live page can change topics repeatedly or leave and rejoin a cluster.
    # Carry hashes only, for as long as those reports remain on the wire.
    history = {row["sourceId"]: row["displacedRoots"] for row in previous_items
               if row.get("sourceId") and row.get("displacedRoots")}
    displaced = {root: value for entry in history.values() for root, value in entry.items()}
    occupied = set(by_event) | reserved | routes | set(displaced) | set(displaced.values())
    renamed = {}
    for key, rows in sorted(by_event.items()):
        prior = inherited.get(key)
        own = prior and (key == prior.get("eventId", prior["key"]) or
                         (key not in reserved and (key == prior["key"] or key in prior.get("aliases", []))))
        if key in displaced or ((key in reserved or key in routes) and not own):
            prior_key = displaced.get(key)
            if prior and prior_key == prior["key"] and prior_key not in by_event:
                replacement = prior_key
            else:
                seed = ["split", key, prior_key, sorted(r["sourceId"] for r in rows)]
                n = 0
                replacement = digest([seed, n])[:10]
                while replacement in occupied:
                    n += 1
                    replacement = digest([seed, n])[:10]
            occupied.add(replacement)
            renamed[key] = replacement
        for row in rows:
            row["eventKey"] = renamed.get(key, key)
            if prior:
                row["eventId"] = prior.get("eventId", prior["key"])
    for root_key, rows in by_event.items():
        for row in rows:
            row.pop("displacedRoots", None)
            roots = {root: renamed.get(root, old) for root, old in history.get(row["sourceId"], {}).items()}
            if root_key in renamed:
                roots[root_key] = renamed[root_key]
            if roots:
                row["displacedRoots"] = roots
    for event in events:
        event["key"] = renamed.get(event["key"], event["key"])
    return ({renamed.get(k, k): v for k, v in by_event.items()},
            {renamed.get(k, k): v for k, v in inherited.items()})



def prepare(items, events, previous_items=(), previous_events=(), checked_at="", reviews=None, blocked=(), *, filtered_summaries=()):
    import story_changes
    # Stale fallback can pass the same dictionaries for both editions.
    previous_items = [dict(r) for r in previous_items if r.get("sourceVersion")]
    old_sources = {r.get("url"): r for r in previous_items}
    by_event = {}
    event_leads = {event.get("key"): lead_identity(event.get("title")) for event in events}
    revisions = {r.get("key"): dict(r) for r in previous_events if r.get("evidenceRevision")}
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
        # A display filter can remove an unchanged excerpt. Keep the new
        # version and revoke superseded approvals, without inventing an edit.
        filtered = (previous and url in filtered_summaries and not row.get("summary")
                    and previous.get("title") == row.get("title") and previous.get("source") == row.get("source")
                    and all(previous.get(k) == row.get(k) for k in HASH_FIELDS if k != "summary"))
        if previous and not filtered and (
                any(lead_identity(previous.get(field)) != lead_identity(row.get(field)) for field in ("title", "summary"))
                or (previous.get("approvedUpdate") and review_anchor_version(previous) != content_version
                    and previous["approvedUpdate"].get("kind") == "reviewed-claim")):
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
        # Never copy a superseded excerpt or citation into the new edition.
        row.pop("updateRemovedAt", None)
        if previous and not row.get("approvedUpdate"):
            removed = checked_at if previous.get("approvedUpdate") else previous.get("updateRemovedAt")
            if removed:
                row["updateRemovedAt"] = removed
        if row.get("eventKey"):
            by_event.setdefault(row["eventKey"], []).append(row)

    versions = {r["sourceId"]: r["sourceVersion"] for r in items if r.get("sourceId") and r.get("sourceVersion")}
    for event in events:
        proof = event.get("evidence") or {}
        contest = proof.get("contest") or {}
        if contest.get("state") == "active":
            # Never rebind an old pair to new text at the same URL on fallback.
            bound = {side + "Version": versions.get(contest[side]) for side in ("claim", "challenge")}
            if not all(bound.values()) or any(contest.get(k, v) != v for k, v in bound.items()):
                import news_index
                proof["contest"] = {"state": "unresolved", "scope": contest["scope"]}
                proof["label"] = news_index.evidence_label(proof)
            else:
                proof["contest"] = {**contest, **bound}

    inherited = _continuity(by_event, revisions, previous_items)
    by_event, inherited = _assign_keys(by_event, events, revisions, inherited, previous_items)
    live_keys = set(by_event) | {e["key"] for e in events}
    reserved = {p.get("eventId", k) for k, p in revisions.items()}
    alias_counts = Counter(a for p in inherited.values() for a in p.get("aliases", []))
    for event in events:
        key = event["key"]
        rows = by_event.get(key, [])
        sources = sorted((r["sourceId"], r["sourceVersion"]) for r in rows)
        prior = inherited.get(key)
        event_id = (prior or {}).get("eventId", key)
        event["eventId"] = event_id
        aliases = {a for a in (prior or {}).get("aliases", []) if alias_counts[a] == 1}
        event["aliases"] = sorted(({key} | (aliases - live_keys - reserved)) - {event_id})
        event["evidenceSources"] = sources
        changes = story_changes.collect(event, rows, prior, old_sources, checked_at)
        event.pop("changeLog", None)
        if changes:
            event["changeLog"] = changes
        if event.get("firstSeenAt") and prior and prior.get("firstSeenAt"):
            event["firstSeenAt"] = min(event["firstSeenAt"], prior["firstSeenAt"])
        if "score" in event:
            event["peakScore"] = max(event["score"], (prior or {}).get("peakScore", 0))
            event["peakReports"] = max(len(sources), (prior or {}).get("peakReports", 0))
        stage = (event.get("development") or {}).get("stage", "")
        contest = (event.get("evidence") or {}).get("contest")
        event["evidenceRevision"] = digest([SCHEMA, event_id, stage, event.get("origin"), sources,
                                            *([contest] if contest else [])])
        # Retain a bounded cursor so loss of an older rolling article is not a new development.
        current_markers = set()
        if contest and contest["state"] == "active":
            current_markers.add(digest(["dispute", contest["scope"]]))
        for row in rows:
            claim = row.get("approvedUpdate")
            if claim or row.get("correction"):
                current_markers.add(digest([terms_key(row.get("title", "")),
                    claim["text"] if claim else "", (row.get("correction") or {}).get("at"),
                    *([row["sourceId"]] if row.get("correction") else [])]))
            if row.get("updateRemovedAt"):
                current_markers.add(digest(["removed", row["sourceId"], row["updateRemovedAt"]]))
        # Material milestones can be headline-only, including a denial or changed toll.
        def steps(record):
            return {digest(["step", lead_identity(point.get("title")), point.get("delta", "")])
                    for point in record.get("timeline", [])
                    if point.get("kind") in {"development", "number-change", "correction"}
                    or point.get("kind") in {"confirmation", "official"} and point.get("delta")}
        current_markers.update(steps(event))
        previous_markers = list((prior or {}).get("materialMarkers", ()))
        # Backfill already published steps without notifying readers again.
        previous_markers.extend(sorted(steps(prior or {}) - set(previous_markers)))
        for row in rows:
            if row.get("correction") and old_sources.get(row["url"], {}).get("correction") == row["correction"]:
                fields = [terms_key(row.get("title", "")), (row.get("approvedUpdate") or {}).get("text", ""),
                          row["correction"].get("at")]
                legacy = digest(fields)
                if legacy in previous_markers:
                    previous_markers[previous_markers.index(legacy)] = digest([*fields, row["sourceId"]])
        # Bound only departed markers. Evicting a live marker would flag
        # an unchanged high-volume story as new on every subsequent poll.
        additions = sorted(current_markers - set(previous_markers))
        departed = [m for m in previous_markers if m not in current_markers][-24:]
        event["materialMarkers"] = departed + sorted(current_markers)
        prior_stage = ((prior or {}).get("development") or {}).get("stage", "")
        cursor = (prior or {}).get("materialRevision")
        event["materialRevision"] = (cursor if cursor and not additions and stage == prior_stage
                                     else digest([stage, event["materialMarkers"]]))
        for row in rows:
            row["eventId"] = event_id
            row["evidenceRevision"] = event["evidenceRevision"]


def scoped_updates(items, events, cutoff, limit=8, tags=None):
    """Select one attributable update per event and drop exact repeated statements."""
    by_key = {}
    for row in items:
        if not row.get("contested") and row.get("approvedUpdate") and row.get("t", "") >= cutoff and (tags is None or row.get("tag") in tags):
            by_key.setdefault(row.get("eventKey"), []).append(row)
    selected, statements = [], set()
    for event in events:
        if event.get("digestEligible") is False or (event.get("evidence") or {}).get("status") == "disputed":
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
