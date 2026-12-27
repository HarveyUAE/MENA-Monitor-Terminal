"""The story index the News tab reads: per-event impact, milestones, evidence label and primary records, and the slim
data/news.json built from them.

Everything here is deterministic. Nothing is generated or inferred beyond fixed keyword rules (data/impact-rules.json,
shared with implications.js), the theatre table (data/taxonomy.json, shared with taxonomy.js) and arithmetic on the
numbers a headline states. ``annotate_event`` runs inside ``fetch_feeds.build_events`` so feed.json events carry the
fields too; ``build`` makes the slim file; the command line rebuilds both from an existing feed.json.

Usage: python3 scripts/news_index.py [--feed data/feed.json] [--out data/news.json]
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from digest_quality import independent_sources, secondary_report

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
VERSION = 1
GN = " (via Google News)"
MAX_TIMELINE = 8
INDEX_BUDGET = 360_000
LEAD_NOTES = 60
MAX_MARKETS = 4
ARABIC = re.compile(r"[؀-ۿݐ-ݿ]")
CORRECTION = re.compile(r"\b(?:correction|corrects?|corrected|retracts?|retracted|clarif(?:ies|ied|ication)|"
                        r"walks? back|revises?|revised)\b", re.I)
IRAN = re.compile(r"\b(?:iran|iranian|irgc|hormuz|tehran)\b", re.I)
NUMBER_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen twenty".split())}
TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_WORDS = re.compile(r"\b(?:(" + "|".join(TENS) + r")(?:[- ](one|two|three|four|five|six|seven|eight|nine))?|(" + "|".join(w for w in NUMBER_WORDS if w != "zero") + r"))\b", re.I)
# Numbers that count no casualties: ages, dates, durations, money, shares, ordinals. "No one" is not one.
_NOT_A_COUNT = re.compile(
    r"\bno[- ]one\b|\bnone\b|\b1 of (?:the )?\d+\b|\bone[- ](?!\w*(?:killed|dead|injured|wounded|missing))(?:sided|state|time|day|year)\b|\b(?:aged?|day) \d+\b"
    r"|\b\d+[- ](?:year|month|week|day|hour|minute)s?[- ]?old\b|(?<=[a-z]), \d{1,3},|(?<=[a-z]) \(\d{1,3}\)"
    r"|\b\d+(?:st|nd|rd|th)\b|\b\d+[- ](?:year|month|week|day|hour|minute|mile|km|kilomet\w+|point)s?\b|[$€£]\s?\d[\d.,]*\w*|\b\d[\d.,]*\s?(?:%|percent|per cent|million|billion|[mb]n\b)"
    r"|\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w* \d{1,2}\b", re.I)
_YEAR = re.compile(r"\b(?:19|20)\d\d\b(?! (?:people|killed|dead|injured))", re.I)      # "2,000" is a count, 2020 a year
_ABOUT = r"(?:at least|more than|as many as|nearly|almost|about|around|over|some|up to|another|a further)"
_N = r"(?<![\w.,-])(\d{1,6})(?![\w,.]*\d)"
_MANY = {"dozens": 24, "scores": 40, "hundreds": 200}
# "Commander, 3 Iranians killed" and "three Iranians and a commander killed" count four people between them, not three.
_VICTIM = r"(?:commanders?|chiefs?|leaders?|generals?|officers?|officials?|scientists?|advisers?|members?|fighters?|soldiers?|civilians?|wom[ae]n|m[ae]n|child(?:ren)?|girl|boy|nurses?|workers?|Iraqis?|Iranians?)"
_SHARED = re.compile(rf"\b{_VICTIM}(?:,| and|, and) \d+ (?!(?:others? |more |people )?(?:injured|wounded|hurt|missing|arrested|detained))|(?<![\w.,-])(?<!including )\d+ (?:(?!(?:wound|injur|hurt|includ)\w*)[\w-]+ ){{1,3}}and (?:(?:an?|the) )?(?:(?!(?:wound|injur|hurt|includ|leav|left)\w*)[a-zA-Z][\w-]* ){{0,3}}?{_VICTIM}\b(?! (?:\w+ )?(?:injured|wounded|hurt))", re.I)
_BETWEEN = r"(?:[ -](?!(?:after|as|by|in|on|at|over|since|when|from|and|or|for|to|of the|hours?|days?|weeks?|months?|years?|strikes?|attacks?|drones?|missiles?|rockets?|mines?|tankers?|ships?|vessels?|cars?|among)\b)[a-z'’-]+){0,3}?[ -](?:(?:were|was|are|is|have|has|been|reported|feared|confirmed|said|reportedly) ){0,2}"
_HARMED = (("deaths", r"(?:killed|dead|die[sd]?|deaths?|slain|martyred)", r"kill(?:s|ed|ing)?|claim(?:s|ed) the lives of"),
           ("injured", r"(?:injured|wounded|hurt|injuries)", r"(?:injur|wound)(?:e?s|e?d|ing)"), ("missing", r"missing", None), ("casualties", r"casualties", None))
_COUNTED = [(unit, re.compile(rf"(?:\b({_ABOUT}) )?(?:{_N}|\b(dozens|scores|hundreds)(?: of)?)({_BETWEEN}){after}\b", re.I),
             before and re.compile(rf"\b(?:{before}) (?:({_ABOUT}) )?(?:{_N}(?! (?:hours?|days?|weeks?|months?|years?|drones?|missiles?|rockets?|tankers?|ships?|times)\b)|(dozens|scores|hundreds)\b)", re.I))
            for unit, after, before in _HARMED]
_TOLL = re.compile(rf"\btoll\b[^\d.;:]{{0,45}}?{_N}", re.I)
KIND_ORDER = ("first", "official", "correction", "number-change", "development", "confirmation", "update")
_CACHE = {}


def load_json(name, default):
    path = DATA / name
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return default
    hit = _CACHE.get(name)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    _CACHE[name] = (mtime, doc)
    return doc


def taxonomy():
    doc = load_json("taxonomy.json", {})
    return {t["id"]: t for t in doc.get("theatres", [])} if isinstance(doc, dict) else {}


def rules():
    doc = load_json("impact-rules.json", {})
    if not isinstance(doc, dict) or doc.get("version") != 1:
        return {"indicators": [], "markets": [], "lowerText": None}
    compiled = {"indicators": [], "markets": []}
    for r in doc.get("indicators", []):
        compiled["indicators"].append({**r, "_text": re.compile(r["text"], re.I)})
    for r in doc.get("markets", []):
        compiled["markets"].append({**r, "_text": re.compile(r["text"], re.I)})
    compiled["lowerText"] = re.compile(doc["lowerText"], re.I) if doc.get("lowerText") else None
    return compiled


_RULES = {}


def compiled_rules():
    doc_time = (DATA / "impact-rules.json").stat().st_mtime if (DATA / "impact-rules.json").exists() else 0
    if _RULES.get("t") != doc_time:
        _RULES.update(t=doc_time, rules=rules())
    return _RULES["rules"]


def parse_time(value):
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def canonical(url):
    return re.split(r"[?#]", str(url or ""), maxsplit=1)[0]


# ---- evidence label ---------------------------------------------------------------------------------------------

def evidence_label(evidence):
    """The plain-language line a card shows for an event's evidence, from the collector's own status and counts."""
    evidence = evidence or {}
    status = evidence.get("status")
    count = evidence.get("independentCount", evidence.get("newsrooms")) or 0
    if status == "disputed":
        contest = evidence.get("contest") or {}
        return ("Unresolved" if contest.get("state") == "unresolved" else "Disputed") + (
            " · " + contest["scope"] if contest.get("scope") else "")
    if evidence.get("amendment"):
        return "Corrected notice · " + evidence["amendment"]["label"]
    if evidence.get("official") and status in {"confirmed", "attributed"}:
        return "Official record"
    if evidence.get("partisanOnly"):
        return "Unverified claim · " + (evidence.get("sourceScope") or "Partisan or state media only")
    if status == "confirmed":
        return f"Corroborated by {count} newsrooms" if count >= 2 else "Reported, no independent confirmation"
    if status == "attributed":
        who = evidence.get("speaker")
        return f"Attributed to {who}, not independently confirmed" if who else "Attributed, not independently confirmed"
    if status == "claimed":
        return "Claim, not confirmed"
    if status == "reported":
        if evidence.get("unverifiedFigures"):
            return "Reported incident · figures not corroborated"
        if evidence.get("provenance"):
            return (f"Reported by {count} newsrooms · unconfirmed" if count >= 2 else
                    "One eligible newsroom" if count == 1 else "No independent reporting")
        if not count and "independentCount" in evidence:
            return "Reported, no independent confirmation"
        outlets = evidence.get("outlets") or 0
        return f"Reported by {count} independent newsrooms" if count >= 2 else (
            f"Reported by {outlets} outlets, one origin" if outlets >= 2 else "Single source")
    return ""


# ---- milestones -------------------------------------------------------------------------------------------------

def _plain(title):
    """The headline with every count as digits, and without the numbers that count no people."""
    def digits(m):
        return str(TENS[m[1].lower()] + NUMBER_WORDS[(m[2] or "zero").lower()] if m[1] else NUMBER_WORDS[m[3].lower()])
    text = _YEAR.sub(" , ", re.sub(r"\bno[- ]one\b", " ", str(title or ""), flags=re.I))
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", _WORDS.sub(digits, text))
    text = re.sub(r"\b(\d{1,3}) (hundred|thousand)\b", lambda m: str(int(m[1]) * (100 if m[2].lower() == "hundred" else 1000)), text, flags=re.I)
    return _NOT_A_COUNT.sub(" , ", text)


def named_dead(title):
    """How many dead a headline names when its number leaves someone out: "commander, 3 Iranians killed" names four. Else 0."""
    text = _plain(title)
    match = _SHARED.search(text) if re.search(r"\b(?:kill|dead|die[sd]?|slain)", text, re.I) else None
    return sum(map(int, re.findall(r"\d+", match[0]))) + (len(re.findall(r"\d+", match[0])) == 1) if match else 0


def casualty_figures(title):
    """{unit: (number, words, rough)} for the people a headline counts as dead, hurt or missing: "more than 40 injured" is
    {"injured": (40, "40", True)}. An age, a date, a sum of money or "no one" is not a count. When in doubt, no figure."""
    text = _plain(title)
    found = {}
    def add(unit, about, number, many, between=""):
        n = int(number) if number else _MANY[many.lower()]
        # "Three Iranians killed" counts the Iranians; a fourth victim may be someone else's.
        rough = bool(about or many or re.search(r"\b[A-Z][a-z]+(?:ns?|is?|se)\b", between))
        if unit == "deaths" and _SHARED.search(text):
            return
        if n and n > found.get(unit, (0,))[0]:
            found[unit] = (n, number or many.lower(), rough)
    for unit, after, before in _COUNTED:
        for m in after.finditer(text):
            add(unit, m[1], m[2], m[3], m[4])
        for m in before.finditer(text) if before else ():
            add(unit, m[1], m[2], m[3])
    for m in _TOLL.finditer(text):
        if not (found.get("deaths") and int(m[1]) > 1000):    # "kills six more as toll reaches 74,968": six died here
            add("deaths", "", m[1], "")
    return found


DISPLACED = re.compile(
    r"(?<![\w.,-])(\d{1,3}(?:,\d{3}){1,2}|\d{1,9}) (?:people |residents |civilians )?"
    r"(?:flee|(?:have |has )?fled|(?:were |are |have been )?displaced(?! (?:people|families|persons)))\b", re.I)


def stated_counts(title):
    """Explicit headline figures for checking support from other reports."""
    counts = {unit: n for unit, (n, words, _) in casualty_figures(title).items() if words.isdigit()}
    # A town's daily departures and a region's displaced population are
    # different measures. Do not feed either into casualty progression.
    if match := DISPLACED.search(title or ""):
        counts["displaced"] = int(match[1].replace(",", ""))
    return counts


def newsroom_eligible(row):
    # A named publisher distributed through Google News can carry the claim.
    aggregator = row.get("label") == "aggregator" and not str(row.get("source") or "").endswith(GN)
    return (not aggregator and not secondary_report(row)
            and str(row.get("source") or "").removesuffix(GN) != "The Spectator Index"
            and row.get("label") not in {"partisan", "state", "analysis", "osint", "social", "official"})


def confirmation_eligible(row):
    return (newsroom_eligible(row) and not row.get("claimRole")
            and row.get("evidenceRole", "counted") == "counted")


def milestones(members, headline=""):
    """{url: (kind, delta)} for the reports that mark a step in the story.

    first: the earliest report of this event (an earlier one can be about something else). official: the first primary record. correction: a report that says it corrects or
    retracts. number-change: a stated figure above every earlier one (delta says which). development: another step in the
    story, named in delta (key_events.py). confirmation: the second independent reporting origin. Every other report is an update.
    """
    from key_events import developments    # it reads this module's figures, so it loads later
    ordered = sorted((m for m in members if m.get("url")), key=lambda m: str(m.get("t") or ""))
    marks = {}
    if not ordered:
        return marks
    eligible = []
    found = developments(ordered, headline)
    start = next((i for i, kind, _ in found if kind == "first"), 0)
    steps = {i: (kind, label) for i, kind, label in found if kind != "first"}
    official_done, confirmed_done = False, False
    for i, m in enumerate(ordered):
        kind, delta = "update", ""
        step, label = steps.get(i, ("", ""))
        other = False
        if not confirmed_done and confirmation_eligible(m):
            eligible.append(m)
            other = len(independent_sources(eligible)) >= 2
        # Amended notices may be the only publication. Preserve their publication time.
        notice = direct_official(m) and m.get("source") == "UKMTO"
        update = notice and re.match(r"^UPDATE\s+(\d{1,3})\s*:", m.get("summary") or "", re.I)
        if update:
            corrected = re.search(r"\b(?:was not struck|not hit|correction|incorrectly|in error)\b", m["summary"], re.I)
            kind, delta = ("correction" if corrected else "development"), "UKMTO update " + update[1]
        elif i == start:
            kind = "first"
        elif direct_official(m) and not official_done:
            kind, delta = "official", label
        elif CORRECTION.search(m.get("title") or ""):
            kind, delta = "correction", label
        elif step == "number-change":
            kind, delta = step, label
        elif other and not confirmed_done:
            kind, delta = "confirmation", label
        elif step:
            kind, delta = "development", label
        official_done = official_done or direct_official(m)
        confirmed_done = confirmed_done or other
        marks[m["url"]] = (kind, delta)
    return marks


def milestone_timeline(event, members):
    """Event timeline, oldest first, with each entry's kind (and delta). Milestone reports are kept first, up to MAX_TIMELINE."""
    marks = milestones(members, event.get("title") or "")
    evidence = event.get("evidence") or {}
    if (evidence.get("status") != "confirmed" or evidence.get("partisanOnly")
            or (evidence.get("independentCount", evidence.get("newsrooms")) or 0) < 2):
        marks = {url: ("development" if mark[1] else "update", mark[1]) if mark[0] == "confirmation" else mark for url, mark in marks.items()}
    rows = {m["url"]: m for m in members if m.get("url")}
    have = {row.get("url"): row for row in event.get("timeline") or ()}
    keep = list(have)
    for url, (kind, _) in marks.items():
        if kind != "update" and url not in have:
            keep.append(url)
    if len(keep) > MAX_TIMELINE:
        musts = {url for url in keep if marks.get(url, ("update",))[0] != "update"}
        last = max(keep, key=lambda u: str(rows.get(u, {}).get("t") or have.get(u, {}).get("t") or ""))
        musts.add(last)
        if len(musts) > MAX_TIMELINE:      # keep how it began and what is newest
            when = lambda u: str(rows.get(u, {}).get("t") or have.get(u, {}).get("t") or "")
            begun = [u for u in musts if marks.get(u, ("",))[0] == "first"][:1]
            musts = {*begun, *sorted(musts - set(begun), key=when)[len(begun) - MAX_TIMELINE:]}
        fill = [u for u in keep if u not in musts]
        keep = [u for u in keep if u in musts or u in fill[:max(0, MAX_TIMELINE - len(musts))]]
    out = []
    for url in keep:
        base = have.get(url)
        if base is None:
            m = rows[url]
            base = {"t": m.get("t"), "source": str(m.get("source") or "").replace(GN, ""), "grade": m.get("grade") or "C3",
                    "title": m.get("title", ""), "url": url}
        kind, delta = marks.get(url, ("update", ""))
        entry = {**base, "kind": kind}
        if delta:
            entry["delta"] = delta
        out.append(entry)
    out.sort(key=lambda e: str(e.get("t") or ""))
    return out


# ---- impact -----------------------------------------------------------------------------------------------------

def impact(event, members):
    """Where the event is, which markets and scenario indicators it touches and which TV scope covers it."""
    tax, rule = taxonomy(), compiled_rules()
    theatre = event.get("theatre") or ""
    info = tax.get(theatre) or {}
    text = " ".join([event.get("title", "")] + [m.get("title", "") for m in members] + [
        (m.get("summary") or "") for m in members[:3]])
    out = {"theatre": theatre, "countries": list(event.get("countries") or []), "entities": list(event.get("entities") or []),
           "tv": info.get("tvScope", "all")}
    if info:
        out["geo"] = dict(info["map"])
    markets = []
    for r in rule["markets"]:
        auto_theatre = theatre in (r.get("theatres") or ()) or (
            r["id"] == "brent" and theatre in {"iran", "redsea"} and event.get("tag") in {"Energy", "Shipping", "Markets"}
        )
        if r["_text"].search(text) or auto_theatre:
            markets.append({"id": r["id"], "why": r["why"]})
    out["markets"] = markets[:MAX_MARKETS]
    scenario = info.get("scenario") or ("iran" if event.get("tag") == "Sanctions" and IRAN.search(text) else "")
    lower = rule["lowerText"]
    direction = "lower" if lower and lower.search(event.get("title", "")) else "raise"
    out["scenarios"] = [{"set": r["set"], "indicator": r["label"], "direction": direction}
                        for r in rule["indicators"] if scenario and r["set"] == scenario and r["_text"].search(text)]
    # A keyword in an account under challenge or a correction (e.g.
    # "tanker was not struck") cannot establish a directional signal.
    proof = event.get("evidence") or {}
    if proof.get("status") == "disputed" or proof.get("amendment") or proof.get("withheld"):
        out["scenarios"] = []
    return out


def add_path_scenarios(event):
    """A tracked development's transmission paths can name a scenario set the keyword rules did not reach."""
    block = event.get("impact")
    profile = event.get("development") or {}
    if not block:
        return
    for path in profile.get("paths") or ():
        scenario = path.get("scenario")
        if scenario and all(s["set"] != scenario for s in block["scenarios"]):
            block["scenarios"].append({"set": scenario, "indicator": path.get("title", ""), "direction": "watch"})


# ---- primary records --------------------------------------------------------------------------------------------

def curated_records():
    doc = load_json("primary-records.json", {})
    out = {}
    if isinstance(doc, dict) and doc.get("version") == 1:
        for row in doc.get("records", []):
            if isinstance(row, dict) and row.get("report") and row.get("url") and row.get("label"):
                out[canonical(row["report"])] = {"label": row["label"], "url": row["url"]}
    return out


OFFICIAL_HOSTS = {
    "U.S. Department of the Treasury": "home.treasury.gov", "Treasury": "home.treasury.gov",
    "IMF": "www.imf.org", "OFAC": "ofac.treasury.gov", "OFSI": "www.gov.uk",
    "U.S. Department of State": "www.state.gov", "U.S. Central Command": "www.centcom.mil",
    "UKMTO": "www.ukmto.org", "EIA": "www.eia.gov", "UN Press": "press.un.org", "UN News": "news.un.org",
}


def direct_official(row):
    host = OFFICIAL_HOSTS.get(row.get("source"))
    return bool(host and row.get("label") == "official" and (row.get("url") or "").startswith(f"https://{host}/"))


def primary_records(members):
    """Official records an event rests on: curated report->record pairs, and reports from official sources."""
    curated, found = curated_records(), {}
    for m in members:
        record = curated.get(canonical(m.get("url")))
        if record:
            found.setdefault(record["url"], record)
        elif direct_official(m):
            found.setdefault(m["url"], {"label": f"Official record · {str(m.get('source') or '').replace(GN, '')}", "url": m["url"]})
    return list(found.values())


# ---- one event ---------------------------------------------------------------------------------------------------

def annotate_event(event, members):
    """Add timeline kinds, evidence.label, impact, primaryRecords and arabicCount to a feed event, in place."""
    members = [m for m in members if isinstance(m, dict)]
    event["timeline"] = milestone_timeline(event, members)
    if isinstance(event.get("evidence"), dict):
        from news_evidence import digest
        proof = event["evidence"]
        proof.pop("amendment", None)
        corrected = {step["url"]: step["delta"] for step in event["timeline"]
                     if step.get("kind") == "correction" and step.get("delta", "").startswith("UKMTO update ")}
        for row in members:
            if (row.get("url") in corrected and row.get("title") == event.get("title")
                    and row.get("source") == "UKMTO" and direct_official(row)):
                proof["amendment"] = {"sourceId": digest(row["url"]), "label": corrected[row["url"]]}
                break
        proof["label"] = evidence_label(proof)
    event["impact"] = impact(event, members)
    event["primaryRecords"] = primary_records(members)
    arabic = sum(1 for m in members if ARABIC.search(m.get("title") or ""))
    if arabic:
        event["arabicCount"] = arabic
    else:
        event.pop("arabicCount", None)
    return event


def annotate_feed(feed):
    """Annotate every event of a stored feed that lacks the fields (used by the command line on an existing feed.json)."""
    by_key = {}
    for row in feed.get("items") or ():
        if row.get("eventKey"):
            by_key.setdefault(row["eventKey"], []).append(row)
    for event in feed.get("events") or ():
        members = by_key.get(event.get("key"), [])
        # Keep the report-level facts the collector already chose; recompute only what a stored event lacks.
        if "impact" not in event or any("kind" not in row for row in event.get("timeline") or ()):
            annotate_event(event, members)
            add_path_scenarios(event)
    return feed


# ---- slim news.json ---------------------------------------------------------------------------------------------

EVENT_FIELDS = ("key", "eventId", "changeLog", "title", "theatre", "origin", "tag", "countries", "entities", "severity", "first", "last",
                "newFactAt", "size", "phase", "score", "exposure", "sources", "evidence", "impact", "summary",
                "primaryRecords", "arabicCount", "regionalLinks", "material", "digestEligible", "note")
# The reader resolves milestones from these reports. Keep theatre for brief_fallback
# and attribution for reviewed updates. Per-report filter tags, country lists and
# severity already travel in feed.json, which is what the filters use.
ITEM_FIELDS = ("t", "title", "source", "url", "theatre", "grade", "eventKey",
               "reportingOrigin", "approvedUpdate", "claimRole")


def slim_development(event):
    dev = event.get("development")
    return {k: dev[k] for k in ("type", "stage", "title", "subject") if k in dev} if isinstance(dev, dict) else None


def compact_index(doc):
    """Keep every event, attributed summary, core risk metadata, and priority notes/timelines in the first download.

    The full feed still supplies the full report body and archive inputs. On a large edition keep the fields used by
    news-index.js and Story Cards/Reader, then fit complete timelines and grounded notes in priority order.
    """
    def size(value):
        return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())

    if size(doc) < INDEX_BUDGET:
        return doc
    rows = []
    for event in doc["events"]:
        row = {k: event[k] for k in ("key", "eventId", "changeLog", "title", "theatre", "tag", "severity", "phase",
                                     "exposure", "score", "last", "newFactAt", "digestEligible", "summary", "impact",
                                     "primaryRecords", "arabicCount", "regionalLinks") if event.get(k) not in (None, "", [])}
        proof = event.get("evidence") or {}
        if proof:
            row["evidence"] = {k: proof[k] for k in ("label", "status", "independentCount", "official", "partisanOnly", "provenance", "unverifiedFigures", "speaker",
                                                      "contestChecked", "contest", "amendment", "withheld")
                               if k in proof}
        rows.append(row)
    slim = {**doc, "events": rows, "items": [], "details": "feed.json"}
    # Unusually large source records can exhaust the budget before timelines.
    # Drop redundant fields first. Never truncate a citation or detach its URL.
    for field in ("regionalLinks", "impact", "primaryRecords", "evidence"):
        if size(slim) < INDEX_BUDGET:
            break
        for row in rows:
            if field != "evidence" or not (row.get(field) or {}).get("contest"):
                row.pop(field, None)
    used = size(slim)

    def fit_notes(pairs):
        """Ship grounded AI notes (the card's "Why it matters") in rank order while the budget lasts."""
        nonlocal used
        for row, event in pairs:
            note = event.get("note")
            if row.get("note") or not isinstance(note, dict) or not note.get("why"):
                continue
            cost = size({"note": note}) - 1
            if used + cost < INDEX_BUDGET:
                row["note"] = note
                used += cost

    # The leading stories get their note before any timeline: a reader sees the note on the card, while the full
    # timeline also arrives with feed.json. Timelines alone once filled the whole budget and no note was shipped.
    ranked = list(zip(rows, doc["events"]))
    fit_notes(ranked[:LEAD_NOTES])
    positions = {}
    for row, event in zip(rows, doc["events"]):
        if not event.get("timeline"):
            continue
        pending, timeline = {}, []
        for entry in event["timeline"]:
            point = dict(entry)
            if "i" in entry:
                old = entry["i"]
                if old not in positions and old not in pending:
                    pending[old] = len(positions) + len(pending)
                point["i"] = positions.get(old, pending.get(old))
            timeline.append(point)
        extra = [doc["items"][i] for i in pending]
        cost = size({"timeline": timeline}) - 1 + sum(size(item) + 1 for item in extra)
        if used + cost < INDEX_BUDGET:
            positions.update(pending)
            slim["items"].extend(extra)
            row["timeline"] = timeline
            used += cost
    fit_notes(ranked)
    return slim


def build(feed, now=None):
    """The slim story index: events with their impact, evidence, milestones and summary, and the reports they cite.

    A report is stored once, in ``items``. An event finds its reports by ``eventKey``; a timeline entry points at its
    report by position (``i``), so long publisher links are not repeated."""
    annotate_feed(feed)
    by_url = {x.get("url"): x for x in feed.get("items") or () if x.get("url")}
    items, index = [], {}

    def keep(url):
        row = by_url.get(url)
        if row is None:
            return None
        if url not in index:
            index[url] = len(items)
            items.append({k: row[k] for k in ITEM_FIELDS if k in row and row[k] not in (None, "", [])})
        return index[url]

    events = []
    for event in feed.get("events") or ():
        row = {k: event[k] for k in EVENT_FIELDS if k in event and event[k] not in (None, "")}
        dev = slim_development(event)
        if dev:
            row["development"] = dev
        for url in event.get("items") or ():
            if by_url.get(url, {}).get("eventKey") == event.get("key"):
                keep(url)
        timeline = []
        for entry in event.get("timeline") or ():
            position = keep(entry.get("url"))
            slim = {k: entry[k] for k in ("t", "kind", "delta") if entry.get(k)}
            if position is None:
                slim.update({k: entry[k] for k in ("source", "title", "url", "grade") if entry.get(k)})
            else:
                slim["i"] = position
                if "t" in slim and slim["t"] == items[position].get("t"):
                    del slim["t"]
            timeline.append(slim)
        row["timeline"] = timeline
        events.append(row)
    sources = feed.get("sources") or {}
    return compact_index({
        "version": VERSION,
        "generatedAt": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated": feed.get("updated"),
        "checkedAt": feed.get("checkedAt"),
        "lastSuccessfulCheck": feed.get("lastSuccessfulCheck"),
        "curatedOnly": bool(feed.get("curatedOnly")),
        "coverage": feed.get("coverage"),
        "sources": {k: sources[k] for k in ("usable", "reachable", "attempted", "configured") if k in sources},
        "events": events,
        "items": items,
    })


def refresh(feed, path, now=None):
    from atomic_io import write_json
    doc = build(feed, now)
    write_json(path, doc, separators=(",", ":"), newline=False)
    return doc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feed", default=str(DATA / "feed.json"))
    parser.add_argument("--out", default=str(DATA / "news.json"))
    parser.add_argument("--summaries", default=str(DATA / "summaries.json"))
    args = parser.parse_args(argv)
    feed = json.loads(Path(args.feed).read_text(encoding="utf-8"))
    try:
        summaries = json.loads(Path(args.summaries).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        summaries = None
    from story_summaries import attach
    if summaries and not feed.get("curatedOnly"):
        attach(feed, summaries)
    doc = refresh(feed, args.out)
    with_summary = sum(1 for e in doc["events"] if e.get("summary"))
    print(f"news index: {len(doc['events'])} events ({with_summary} with a summary), {len(doc['items'])} reports -> {args.out}")


if __name__ == "__main__":
    sys.exit(main())
