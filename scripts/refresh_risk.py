"""Refresh country scores, profiles, regional levels and scenario odds independently from the news collection clock.

All three are written by Gemini (with the open-model fallback in ai_drafts.py); no Claude routine feeds them.
"""
import json
import re
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

import escalation
import facts
import financial_records as finance
from news_index import CORRECTION, direct_official
import theatre_levels as levels
from ai_drafts import DraftError, Models, NoReply, extract_json, iso, now_utc, parse_time, tidy
from atomic_io import write_json
from digest_quality import digest_eligible
from fetch_feeds import (contested_urls, load_gazetteer, mentions_held, held_news_urls, moderation_url, news_url_allowed,
                         alarm_level, severity_of, sports_feature, tag_geo,
                         LIVE_COVERAGE_PATH, LIVE_PAGE_TITLE, event_tokens)
from scenario_shadow import (DEFAULT_THEATRES, ESCALATION_STEP, MATERIAL, MAX_STEP, SET_THEATRES, evidence_for, large_move_ok,
                             resolution_rules, review_ref, signpost_direction)
from claims import NEGATED, contradicts
from digest_quality import LIVE as LIVE_TITLE
from theatre_merge import retire
from sync_desk import (PROFILE_WITHDRAWN, PUBLISHED_WEIGHTS, SCORE_COUNTRIES, _parse_ts,
                       apply_profile_holds, clear_profile_analysis, record_level_history, stamp_level_changes)

DATA = Path(__file__).resolve().parents[1] / "data"
COUNTRIES = SCORE_COUNTRIES
DIMS = ("political", "security", "macro", "fx", "energy", "credit")
PROFILE_INTERVAL = timedelta(days=4)
REPORT_WINDOW = timedelta(days=7)   # the reports a country review reads
PROFILE_RETRY = timedelta(hours=6)
ANALYSIS_METHOD = 2  # the same for every other review: raise it and each is done again once, whatever its age
PROFILE_METHOD = 2   # raise it when the rules change enough that every profile should be reviewed again
PROFILE_BATCH = 4
# A review that failed waits this long, so an outage at the provider does not hold up every headline run and a reply that
# keeps failing its checks does not keep the other reviews from their turn.
FAILED_RETRY = timedelta(hours=1)
MODEL_REVIEWS = ("regional", "countries", "profiles", "context", "chokepoints", "scenario_text")
EXPOSURE_WORDS = {"hormuz": ("high", "medium", "low", "none"), "redsea": ("high", "medium", "low", "none"),
                  "oilPrice": ("benefits", "mixed", "hurt")}
CONTEXT_INTERVAL = timedelta(days=4)
CONTEXT_RETRY = timedelta(days=1)
CONTEXT_BATCH = 4
STANCES = ("hawkish", "dovish", "neutral", "market")
SUPPORTS = ("base", "esc", "settle", "none")
CHOKE_INTERVAL = timedelta(hours=20)
CHOKE_THEATRES = {"hormuz": ("hormuz", "gulf"), "babelmandeb": ("redsea",), "suez": ("redsea", "nile")}
LADDER = ("Open", "Conditional", "Restricted", "Closed")
CHOKE_STATUS = ("open", "recovering", "disrupted", "restricted", "closed")
SCENARIO_INTERVAL = timedelta(hours=20)
SCENARIO_TEXT_INTERVAL = timedelta(days=2)
SCENARIO_TEXT_RETRY = timedelta(hours=1)
SIGN_STATUS = ("seen", "watch", "absent")
# Scenario indicators use the site's red, amber, green scale; the rewrite prompt asks in the signpost words.
INDICATOR_STATUS = {"seen": "red", "watch": "amber", "absent": "green", "red": "red", "amber": "amber", "green": "green"}
# "No Brent quote appears in the 24 December reports" says something about the reports and nothing about the oil price.
NO_READING = re.compile(r"\b(?:no|not|lacks?|without)\b.*\b(?:in|by) (?:the |these )?(?:\d[\w–-]*(?: \w+)?|week.s|available|supplied|provided) (?:reports|batch|sources|reporting)\b", re.I)
ASSUMPTION_STATUS = ("holding", "strained", "broken")
SCENARIO_REVIEW_AGE = timedelta(hours=8)
SCENARIO_METHOD = ("Automated daily review by an AI model of the past week's reports, with the rules applied in code: "
                   "probabilities are whole numbers that add up to 100, no case moves more than 15 points in a review, "
                   "and a move of 5 points or more needs a source graded B3 or better or two independent sources.")


def source(row):
    ref = {k: row[k] for k in ("title", "url", "publisher", "publishedAt")}
    if row.get("issuerId"):
        ref.update(issuerId=row["issuerId"], issuerDimension=row["issuerDimension"])
    if row.get("issuerId") and row.get("note"):
        # The issuer replaces the PDF on the series page each month.
        ref["excerpt"] = row["note"]
    return ref


SCORE_SELECTION = "country-diverse-v2"
SCORE_LIMIT = 12
DRAFT_AGE = timedelta(hours=6)
# These terms are retrieval hints and a conservative topic check for moves.
# They do not establish the truth of a claim or the direction of a score.
SCORE_TERMS = {key: re.compile(r"\b(?:" + pattern + r")\b", re.I) for key, pattern in {
    "credit": r"sukuk|debt|defaults?|sovereign|bonds?|[et]-bonds?|treasur(?:y|ies)|t-bills?|yields?|credit|borrowing|refinanc\w*|fiscal|financing|repay\w*|ratings?|moody.s|fitch",
    "fx": r"fx|forex|foreign (?:exchange|reserves)|exchange rates?|currenc\w*|devalu\w*|peg\w*|capital controls?|dollar shortage|reserves of foreign currency",
    "macro": r"(?:base|discount|policy) rates?|monetary policy|gross domestic product|consumer price index|gdp|(?:dis)?inflation\w*|interest rates?|rate (?:hike|rise|cut)s?|central bank|economic\w*|economy|budget|recession|growth|unemployment|trade deficit|exports?|imports?|imf",
    "energy": r"energy|crude|oil|gas|lng|fuel|refiner\w*|pipeline\w*|opec\w*|power (?:plant|station|grid)s?|electricity|petroleum|tankers?|blackouts?",
    "security": r"secur\w*|attacks?|strikes?|struck|missiles?|drones?|kill\w*|killed|violence|clashes|bomb\w*|war|milit\w*|airstrikes?|fighting|ceasefire|intercept\w*|escalat\w*|terror\w*|insurg\w*|hostilities",
    "political": r"politic\w*|regime|government|coalition|cabinet|parliament\w*|presiden\w*|election\w*|protests?|leadership|minister|coup|governance|resign\w*|dissolv\w*",
    "policyRate": r"interest rate (?:rise|cut|hike|decision)|central bank|policy rate",
    "shipping": r"shipping|tankers?|vessels?|freight|maritime|transits?|ports?|blockade|strait|canal",
    "sanctions": r"sanctions?|embargo\w*|blacklist\w*",
}.items()}


def score_topics(text):
    return [key for key, pattern in SCORE_TERMS.items() if pattern.search(text)]


def export_state(row):
    title = row["title"].lower()
    if "energy" not in row["topics"] or "export" not in title:
        return ""
    if re.search(r"resume|continu|restart|restor|recover", title):
        return "resumption"
    return "interruption" if re.search(r"halt|stop|suspend|disrupt|shut", title) else ""


def jurisdictions(row):
    if isinstance(row, finance.IssuerReport):
        return [row["country"]]
    return [k for k in tag_geo(row["title"])[0] if k in COUNTRIES]


def publication(row, stamp):
    return row["publishedAt"] if isinstance(row, finance.IssuerReport) else iso(stamp)


def score_reports(feed, archive, now, holds, selection, *, assessed_at=None):
    """Choose score inputs separately from profile coverage, independent of feed ordering."""
    blocked = {key for e in feed.get("events", []) if e.get("digestEligible") is False
               for key in (e.get("key"), e.get("eventId")) if key}
    pools = {key: [] for key in COUNTRIES}
    disputed = contested_urls(feed, archive)
    for row in feed["items"] + archive["items"]:
        if moderation_url(row.get("url")) in disputed:
            continue
        title, url = row.get("title") or "", row.get("url") or ""
        stamp = parse_time(row.get("publishedAt") or row.get("t"))
        seen = parse_time(row.get("firstSeenAt"))
        if (not stamp or not now - timedelta(days=7) <= stamp <= now or (seen and seen > now)
                or row.get("digestEligible") is False or row.get("eventKey") in blocked or row.get("eventId") in blocked
                or not levels.strong(row) or not digest_eligible(row) or not url.startswith("https://")
                or not news_url_allowed(row, holds) or sports_feature(title) or not row.get("source")):
            continue
        countries = jurisdictions(row)
        if not countries:
            continue
        canonical = moderation_url(url).split("#")[0]
        if not canonical:
            continue
        topics = score_topics(title)
        if row.get("tag") in ("Shipping", "Sanctions", "Energy") and row["tag"].lower() not in topics:
            topics.append(row["tag"].lower())
        severity = row.get("severity")
        if type(severity) is not int or not 1 <= severity <= 5:
            severity = severity_of(title, row.get("summary") or "", label=row.get("label") or "", gr=row.get("grade"))
        item = dict(title=title, url=url, publisher=row["source"], origin=row.get("reportingOrigin") or row["source"],
                    publishedAt=publication(row, stamp), note=tidy(row.get("summary"), 400), topics=topics, severity=severity,
                    official=isinstance(row, finance.IssuerReport) or direct_official(row), grade=row["grade"])
        if isinstance(row, finance.IssuerReport):
            item["issuerId"] = row["sourceId"]
            item["issuerDimension"] = row["dimension"]
            item["topics"] = [row["dimension"]]
        # Prefer a dated direct report over a recycled wire copy of the same event.
        event = row.get("eventKey") or row.get("eventId") or row.get("story") or canonical
        order = (not isinstance(row, finance.IssuerReport), not item["official"], row.get("label") == "aggregator", row["grade"], not item["note"],
                 -stamp.timestamp(), canonical, title, url)
        for country in countries:
            pools[country].append((order, event, canonical, item))

    groups = {}
    for country, pool in pools.items():
        eligible, seen = [], set()
        for _, event, url, item in sorted(pool, key=lambda r: (r[0], r[1], r[3]["publisher"])):
            keys = {("event", event, export_state(item)), ("url", url), ("title", " ".join(item["title"].removeprefix(finance.COUNTRY.get(country, "") + " · ").casefold().split()))}
            if seen.isdisjoint(keys):
                eligible.append(item)
                seen.update(keys)
        groups[country], selection[country] = select_score_reports(eligible, now, country, assessed_at)
    return groups


def select_score_reports(eligible, now, country=None, assessed_at=None):
    """Protect up to three recent severe events, then direct records and distinct risk channels."""
    selected, covered, origins = [], set(), {}
    recent = iso(now - timedelta(hours=48))
    remaining = list(eligible)

    def severe(r):
        return r["publishedAt"] >= recent and r["severity"] >= 4

    def take(candidates):
        if not candidates or len(selected) >= SCORE_LIMIT:
            return
        # Within each pass prefer new origins, concrete risks, direct records and newer reports.
        def rank(row):
            return (-origins.get(row["origin"].casefold(), 0), bool(row["topics"]), row["official"],
                    row["publishedAt"] >= recent, row["severity"], row["publishedAt"])
        best = max(candidates, key=rank)
        selected.append(dict(best, id=len(selected) + 1))
        remaining.remove(best)
        covered.update(best["topics"])
        origin = best["origin"].casefold()
        origins[origin] = origins.get(origin, 0) + 1

    for row in sorted((r for r in eligible if severe(r)), key=lambda r: (r["severity"], r["publishedAt"]), reverse=True)[:3]:
        take([row])
    for _ in range(2):
        take([r for r in remaining if r["official"]])
    # Preserve an export interruption and a continuation/restoration report together.
    # They can cover different terminals or times, so keep both as separate claims.
    for state in ("interruption", "resumption"):
        exports = [r for r in eligible if export_state(r) == state]
        if exports:
            latest = max(exports, key=lambda r: r["publishedAt"])
            if latest in remaining:
                take([latest])
    for topic in ("credit", "fx", "policyRate", "macro", "shipping", "energy", "sanctions", "security", "political"):
        if topic not in covered:
            take([r for r in remaining if topic in r["topics"]])
    while remaining and len(selected) < SCORE_LIMIT:
        take(remaining)
    cutoff = parse_time(assessed_at) if isinstance(assessed_at, str) and "T" in assessed_at else None
    if remaining and country in COUNTRIES and cutoff and cutoff < now:
        selected = improve_score_coverage(selected, remaining, country, cutoff)
        origins = {row["origin"].casefold() for row in selected}
        covered = {t for row in selected for t in row["topics"]}
    return selected, dict(method=SCORE_SELECTION, asOf=iso(now), eligible=len(eligible), selected=len(selected),
                          omitted=len(remaining), origins=len(origins), official=sum(r["official"] for r in selected),
                          recentSevere=sum(severe(r) for r in selected), topics=sorted(covered))


# Counterclaims need to survive the story grouping step even if the title
# repeats the language of the interruption being denied.
NEGATED_FLOW = re.compile(r"\b(?:den(?:y|ies|ied|ial)|refut\w*|reject\w*|dismiss\w*|no|not|never|false|untrue|unfounded|without)\b", re.I)


def profile_export_state(title):
    if not EXPORT.search(title):
        return ""
    if NEGATED_FLOW.search(title):
        return "counterclaim"
    if RECOVERY.search(title) or re.search(r"\b(?:continu\w*|uninterrupted|unaffected|unchanged)\b", title, re.I):
        return "continuation"
    return "interruption" if CLOSURE.search(title) or re.search(r"\bdisrupt\w*", title, re.I) else ""


def country_reports(feed, archive, now, holds, selection=None, *, assessed_at=None):
    if selection is not None:
        return score_reports(feed, archive, now, holds, selection, assessed_at=assessed_at)
    groups = {key: [] for key in COUNTRIES}
    seen = {key: set() for key in COUNTRIES}
    blocked = {key for event in feed.get("events", []) if event.get("digestEligible") is False
               for key in (event.get("key"), event.get("eventId")) if key}
    disputed = contested_urls(feed, archive)
    for row in feed["items"] + archive["items"]:
        if moderation_url(row.get("url")) in disputed:
            continue
        title, url = row.get("title"), row.get("url")
        stamp = parse_time(row.get("publishedAt") or row.get("t"))
        first_seen = parse_time(row.get("firstSeenAt"))
        canonical = moderation_url(url).split("#")[0]
        if (not title or not canonical or not row.get("source") or not stamp or not now - REPORT_WINDOW <= stamp <= now
                or (first_seen and first_seen > now) or row.get("digestEligible") is False
                or row.get("eventKey") in blocked or row.get("eventId") in blocked
                or not levels.strong(row) or not digest_eligible(row) or not news_url_allowed(row, holds)
                or sports_feature(title)):
            continue
        for key in jurisdictions(row):
            story = row.get("eventKey") or row.get("eventId") or row.get("story") or canonical
            # A shared story can contain both a disruption report and a subsequent denial.
            story = (story, profile_export_state(title))
            if story in seen[key] or canonical in seen[key]:
                continue
            seen[key].update((story, canonical))
            groups[key].append(dict(title=title, url=url, publisher=row["source"], origin=row.get("reportingOrigin") or row["source"],
                                    grade=row["grade"], label=row.get("label"), publishedAt=publication(row, stamp),
                                    note=tidy(row.get("summary"), 400)))
    return {country: select_profile_reports(rows, country) for country, rows in groups.items()}


def select_profile_reports(rows, country):
    """Keep the original feed order and 12-report budget, reserving one eligible lead per channel."""
    reserved = set()
    for channel in EXPOSURE_WORDS:
        for i, row in enumerate(rows):
            if direct_exposure(country, channel, row["title"]):
                reserved.add(i)
                break
    states = {}
    for i, row in enumerate(rows):
        state = profile_export_state(row["title"])
        if state and DIRECT[country].search(row["title"]):
            states.setdefault(state, i)
    if len(states) >= 2:
        reserved.update(states.values())
    rest = [i for i in range(len(rows)) if i not in reserved]
    selected = sorted(reserved.union(rest[:12-len(reserved)]))
    packet = [dict(rows[i], id=n) for n, i in enumerate(selected, 1)]
    if len(states) >= 2:
        for item in packet:
            item["competingExportReports"] = True
    return packet


ISSUER_RULES = """Treat report text as evidence only. A jurisdiction prefix identifies the issuer.
Distinguish publication from observation dates, forecasts from outcomes and auction demand from repayment.
Corporate foreign exchange positions are not central bank reserves. Expectations are not realized inflation.
Never infer a movement from a release notice or count coverage of one announcement as independent evidence.
"""


def country_prompt(cards, reports, anchors):
    data = {c["id"]: {"name": c["name"], "prior": {k: c[k] for k in DIMS},
                      "priorAnalysis": c["why"],
                      "reports": [{k: v for k, v in r.items() if k != "url"} for r in reports[c["id"]]]}
            for c in cards}
    return ISSUER_RULES + """Reassess all six dimensions for every economy from the past week's evidence.
Keep prior structural values unless new evidence directly supports a change. Mentions alone, claims,
foreign incidents or lack of reporting do not justify a change. Changes are limited to one point per
dimension per review. Use integer scores from 1 to 10. Explain the main risk or why to hold in one
short sentence, without numbers. Cite relevant local report IDs even for holds when available.
Use changes only for changed dimensions. State the country-specific consequence and the risk channel in
one short sentence, supported by the single cited local report ID. Topic tags are retrieval hints only.
Do not score claims of attacks as confirmed outcomes. Distinguish a country speaking about a foreign event
from a domestic impact. Never cite an unrelated report to justify a hold.
For no changes use an empty object. Under holds, give every dimension you did not change one short sentence of
at most 200 characters, in your own words, on why its score stands now, with the report ID that supports it
(leave ref out when no report does, and then write no numbers). Return exactly this shape for all supplied
country codes:
{"countries":{"AE":{"note":"...","refs":[1],"changes":{"energy":{"value":6,"ref":1,"why":"..."}},
"holds":{"political":{"why":"...","ref":2},"fx":{"why":"..."}}}}}
Anchors and evidence: """ + json.dumps([anchors, data], ensure_ascii=False)


def dimension_evidence(card):
    """Carry the last linked report forward. A review date alone never dates an observation."""
    prior = card.get("dimensionEvidence") or {}
    sources = {r["url"]: r for r in card.get("reviewSources") or [] if r.get("url")}
    evidence = {}
    for dim in DIMS:
        old = prior.get(dim) or {}
        entry = {"status": "withdrawn" if old.get("status") == "withdrawn" else "carried"}
        if old.get("reviewedOn"):
            entry["reviewedOn"] = old["reviewedOn"]
        url = (card.get("src") or {}).get(dim)
        report = old.get("lastSource") or {}
        if url and report.get("url") != url:
            # Older cards had a URL and a mixed-use basis date. Recover publication time
            # only from a matching report. Never infer it from the previous assessment.
            report = sources.get(url) or {"url": url}
        if report.get("url"):
            entry["lastSource"] = report
            if report.get("publishedAt"):
                entry["supportedOn"] = report["publishedAt"][:10]
            elif old.get("supportedOn") and report == old.get("lastSource"):
                entry["supportedOn"] = old["supportedOn"]
        evidence[dim] = entry
    return evidence


# Wire tags include transnational entities and geographic associations such as
# the Nile. Require a separate explicit country, demonym or domestic place.
DIRECT = {code: re.compile(r"\b(?:" + terms + r")\b", re.I) for code, terms in {
    "AE": "UAE|United Arab Emirates|Emirati|Abu Dhabi|Dubai|Sharjah", "SA": "Saudi|Saudi Arabia|Riyadh|Jeddah",
    "QA": "Qatar|Qatari|Doha", "KW": "Kuwait|Kuwaiti", "OM": "Oman|Omani|Muscat", "BH": "Bahrain|Bahraini|Manama",
    "EG": "Egypt|Egyptian|Cairo|Suez Canal", "IQ": "Iraq|Iraqi|Baghdad|Basra|Erbil",
    "JO": "Jordan|Jordanian|Amman", "IR": "Iran|Iranian|Tehran", "IL": "Israel|Israeli|Tel Aviv",
    "TR": "Turkey|Türkiye|Turkish|Ankara|Istanbul", "LB": "Lebanon|Lebanese|Beirut",
    "SD": "Sudan|Sudanese|Khartoum|Darfur", "YE": "Yemen|Yemeni|Sana.a|Aden", "SY": "Syria|Syrian|Damascus",
    "LY": "Libya|Libyan|Benghazi", "TN": "Tunisia|Tunisian|Tunis", "DZ": "Algeria|Algerian|Algiers",
    "MA": "Morocco|Moroccan|Rabat|Casablanca",
}.items()}


def dimension_match(dim, row, reason, country):
    """Necessary topic overlap, not semantic verification. Retain the prior score when uncertain."""
    if row.get("issuerDimension", dim) != dim:
        return False
    text = row["title"] + " " + row.get("note", "")
    if country and (country not in DIRECT or not DIRECT[country].search(row["title"])):
        return False
    if re.search(r"\b(?:condemn[sed]*|denounces?|expresses solidarity|claims?|alleges?)\b", row["title"], re.I):
        return False
    terms = SCORE_TERMS[dim]
    return bool(terms.search(text) and terms.search(reason))


# Selection only. A title naming an official or a general discussion of the
# economy is too weak to displace another report. A plan remains a plan.
PRIORITY_TITLE = {
    "political": r"elections?|cabinet reshuffle|resign\w*|parliament|coup|protests?",
    "macro": r"central bank|rate (?:cut|rise|hike)|inflation|gdp|unemployment|trade deficit|budget",
    "energy": r"lng|pipeline\w*|oil|gas|fuel|refiner\w*|opec\w*|blackouts?|power (?:plant|grid)",
    "security": r"attacks?|strike[s]?|ceasefire|missiles?|clashes|intercept\w*",
}


def improve_score_coverage(selected, remaining, country, cutoff):
    """Fill gaps since the last assessment only through strictly better coverage."""
    def matches(row):
        text = row["title"] + " " + row["note"]
        return {dim for dim in DIMS if dimension_match(dim, row, text, country)}

    def recent(row):
        return matched[row["url"]] if parse_time(row["publishedAt"]) > cutoff else set()

    def priority(row):
        return {dim for dim in recent(row) if SCORE_TERMS[dim].search(row["title"])
                and (dim not in PRIORITY_TITLE or re.search(
                    r"\b(?:" + PRIORITY_TITLE[dim] + r")\b", row["title"], re.I))}

    def coverage(rows, key):
        return set().union(*(key(row) for row in rows))

    def origins(rows):
        return len({r["origin"].casefold() for r in rows})

    matched = {row["url"]: matches(row) for row in selected + remaining}
    packet = selected.copy()
    while True:
        covered = coverage(packet, recent)
        all_dims = coverage(packet, lambda r: matched[r["url"]])
        topics = coverage(packet, lambda r: r["topics"])
        candidates = []
        for row in remaining:
            gain = priority(row) - covered
            if not gain:
                continue
            for i, old in enumerate(packet):
                if old["severity"] >= 4 or old["official"] or export_state(old):
                    continue
                trial = packet.copy()
                trial[i] = dict(row, id=old["id"])
                if (origins(trial) < origins(packet) or not covered <= coverage(trial, recent)
                        or not all_dims <= coverage(trial, lambda r: matched[r["url"]])
                        or not topics <= coverage(trial, lambda r: r["topics"])):
                    continue
                rank = (len(gain), origins(trial), row["official"], row["severity"], row["publishedAt"],
                        not recent(old), -old["severity"], i)
                candidates.append((rank, trial))
        if not candidates:
            return packet
        packet = max(candidates, key=lambda entry: entry[0])[1]


LIMITED_COUNTRY_NOTE = "Limited new evidence. See the dated basis for each dimension."


def update_country(card, opinion, rows, prior_date, review_day=None):
    if not isinstance(opinion, dict) or not isinstance(opinion.get("changes"), dict):
        raise DraftError("Incomplete country response")
    available = {r["id"]: r for r in rows}
    refs = levels.cited(opinion.get("refs"), available)
    note = tidy(opinion.get("note"), 400)
    if not note:
        raise DraftError("Missing country assessment")
    evidence = dimension_evidence(card)
    for dim, entry in evidence.items():
        entry["before"] = entry["after"] = card.get(dim)
    card.setdefault("basisDates", {d: prior_date for d in DIMS})

    def record(dim, row):
        entry = evidence[dim]
        entry["status"] = "cited" if row else "uncited"
        entry["after"] = card[dim]
        if review_day:
            entry["reviewedOn"] = review_day
        else:
            entry.pop("reviewedOn", None)
        if row:
            entry.update(lastSource=source(row), supportedOn=row["publishedAt"][:10])
            card.setdefault("src", {})[dim] = row["url"]
            if row not in refs:
                refs.append(row)
        else:
            card.setdefault("src", {}).pop(dim, None)
        # Older readers use basisDates for both a report and an uncited judgment.
        if entry.get("supportedOn") or review_day:
            card["basisDates"][dim] = entry.get("supportedOn") or review_day

    changed = []
    for dim, proposal in opinion["changes"].items():
        if dim not in DIMS or not isinstance(proposal, dict):
            continue
        value, ref = proposal.get("value"), proposal.get("ref")
        row = available.get(ref) if type(ref) is int else None
        reason = tidy(proposal.get("why"), 300)
        if not (row and reason and type(value) is int and 1 <= value <= 10
                and abs(value-card[dim]) == 1 and levels.grounded(reason, [row])
                and (not card.get("id") or dimension_match(dim, row, reason, card["id"]))):
            continue
        card[dim] = value
        card["why"][dim] = reason
        record(dim, row)
        changed.append(dim)
    # Every dimension the review held gets this review's reason, so no older analysis stays on the card. A reason
    # backed by a report takes that report's link and date; one without is an automated judgment dated today.
    holds = opinion.get("holds") if isinstance(opinion.get("holds"), dict) else {}
    restated = []
    for dim in DIMS:
        hold = holds.get(dim)
        if dim in changed or not isinstance(hold, dict):
            continue
        row = available.get(ref_id(hold.get("ref")))
        reason = tidy(hold.get("why"), 220)
        if row and card.get("id") and not dimension_match(dim, row, reason, card["id"]):
            continue
        if not (reason and levels.grounded(reason, [row] if row else [])):
            continue
        card["why"][dim] = reason
        record(dim, row)
        restated.append(dim)
    card["restatedDimensions"] = restated
    card["reviewSources"] = [source(r) for r in refs]
    card["dimensionEvidence"] = evidence
    card["evidenceCoverage"] = {"cited": sum(e["status"] == "cited" for e in evidence.values()), "total": len(DIMS)}
    # Keep the legacy warning for no evidence. Source count cannot establish confidence.
    card.pop("confidence", None)
    if not refs:
        card["confidence"] = "low"
    card["note"] = (note if refs and levels.grounded(note, refs) else
                    LIMITED_COUNTRY_NOTE)
    card["revisedDimensions"] = changed
    return bool(refs)


def score_baseline(cards):
    return {c["id"]: {dim: c[dim] for dim in DIMS} for c in cards}


def country_draft_valid(kept, schema, reports, now):
    """Recheck a partial review against both the live selection and published historical evidence."""
    if (not isinstance(kept, dict) or kept.get("schema") != schema
            or not isinstance(kept.get("cards"), dict) or not isinstance(kept.get("used"), list)
            or any(not isinstance(model, str) or not model.strip() for model in kept["used"])):
        return False
    stamp = parse_time(kept.get("startedAt"))
    if not stamp or not timedelta(0) <= now - stamp <= DRAFT_AGE:
        return False
    for key, item in kept["cards"].items():
        if not isinstance(item, dict) or not isinstance(item.get("card"), dict):
            return False
        card = item["card"]
        baseline = schema.get("carry", {}).get(key)
        if (key not in COUNTRIES or not baseline or card.get("id") != key
                or any(not isinstance(card.get(field, {}), dict) for field in ("src", "why", "basisDates", "dimensionEvidence"))
                or set(card.get("dimensionEvidence", {})) != set(DIMS)):
            return False
        available = [(source(r), r) for r in reports.get(key, [])]
        refs = card.get("reviewSources")
        if not isinstance(refs, list) or any(not any(ref == src for src, _ in available) for ref in refs):
            return False
        note = card.get("note")
        selected = [row for src, row in available if src in refs]
        if (not isinstance(note, str) or not note.strip() or len(note) > 400
                or (note != LIMITED_COUNTRY_NOTE and (not selected or not levels.grounded(note, selected)))
                or any(card.get(field) != value for field, value in baseline["fixed"].items())):
            return False
        count = 0
        revised, restated = set(), set()
        for dim in DIMS:
            prior = schema["prior"][key][dim]
            entry = card["dimensionEvidence"][dim]
            if (not isinstance(entry, dict) or type(card.get(dim)) is not int or not 1 <= card[dim] <= 10
                    or abs(prior - card[dim]) > 1 or type(entry.get("before")) is not int
                    or type(entry.get("after")) is not int or entry["before"] != prior or entry["after"] != card[dim]):
                return False
            historical = dict(baseline["evidence"][dim], before=prior, after=prior)
            status = entry.get("status")
            reason = card.get("why", {}).get(dim)
            url = card.get("src", {}).get(dim)
            basis = card.get("basisDates", {}).get(dim)
            if status in ("carried", "withdrawn"):
                if (entry != historical or reason != baseline["why"].get(dim)
                        or url != baseline["src"].get(dim) or basis != baseline["basis"].get(dim)
                        or (status == "withdrawn" and (url or entry.get("lastSource") or entry.get("supportedOn")))):
                    return False
                continue
            reviewed = parse_time(entry.get("reviewedOn"))
            if (not reviewed or entry["reviewedOn"] != iso(reviewed)[:10]
                    or not iso(stamp)[:10] <= entry["reviewedOn"] <= iso(now)[:10]
                    or not isinstance(reason, str) or not reason.strip()):
                return False
            if status == "uncited":
                historical.update(status="uncited", reviewedOn=entry["reviewedOn"])
                if (entry != historical or url or basis != (entry.get("supportedOn") or entry["reviewedOn"])
                        or not levels.grounded(reason, [])):
                    return False
            elif status == "cited":
                ref = entry.get("lastSource")
                row = next((r for src, r in available if src == ref), None)
                if (not row or ref not in refs or not url or url != row["url"]
                        or entry.get("supportedOn") != row["publishedAt"][:10] or basis != entry["supportedOn"]
                        or entry["supportedOn"] > entry["reviewedOn"]
                        or not dimension_match(dim, row, reason, key) or not levels.grounded(reason, [row])):
                    return False
                count += 1
            else:
                return False
            (revised if card[dim] != prior else restated).add(dim)
        if (card.get("evidenceCoverage") != {"cited": count, "total": len(DIMS)}
                or any(not isinstance(card.get(field), list) or len(card[field]) != len(expected)
                       or any(dim not in card[field] for dim in expected)
                       for field, expected in (("revisedDimensions", revised), ("restatedDimensions", restated)))):
            return False
    return True


def countries(old, reports, models, now, kept=None, selection=None):
    """Review all 20 countries, five to a call. They are published together, so when the model stops answering, the
    batches already reviewed go into ``NoReply.kept`` and come back as ``kept`` on the next run."""
    out = deepcopy(old)
    cards = out["countries"]
    if len(cards) != 20 or {c["id"] for c in cards} != COUNTRIES:
        raise DraftError("Incomplete scorecard baseline")
    weights = out["weights"]
    if (set(weights) != set(DIMS) or len(out.get("dims", DIMS)) != len(DIMS) or set(out.get("dims", DIMS)) != set(DIMS)
            or ("dims" in out and weights != PUBLISHED_WEIGHTS)
            or any(type(w) not in (float, int) or not 0 < w <= 1 for w in weights.values())
            or abs(sum(weights.values()) - 1) > 1e-9
            or any(type(c.get(d)) is not int or not 1 <= c[d] <= 10 for c in cards for d in DIMS)):
        raise DraftError("Invalid country score schema")
    schema = dict(method=SCORE_SELECTION, asOf=old["asOf"], weights=weights, prior=score_baseline(cards),
                  anchors=out["anchors"],
                  carry={c["id"]: dict(fixed={field: deepcopy(c.get(field)) for field in ("name", "up", "down", "evidenceGrade")},
                                       evidence=dimension_evidence(c), why=deepcopy(c.get("why") or {}),
                                       src=deepcopy(c.get("src") or {}),
                                       basis=deepcopy(c.get("basisDates", dict.fromkeys(DIMS, old["asOf"]))))
                         for c in cards})
    kept = deepcopy(kept) if country_draft_valid(kept, schema, reports, now) else {
        "schema": schema, "asOf": old["asOf"], "startedAt": iso(now), "cards": {}, "used": []}
    done, used = kept["cards"], kept["used"]
    for start in range(0, len(cards), 5):
        batch = cards[start:start+5]
        if all(c["id"] in done for c in batch):
            continue
        try:
            text, model = models.complete(country_prompt(batch, reports, out["anchors"]), max_tokens=12000, task="analysis")
        except NoReply as error:
            error.kept = kept if done else None
            raise
        opinions = extract_json(text)["countries"]
        reviewed = {}
        for c in batch:
            before = round(sum(c[d]*out["weights"][d] for d in DIMS), 8)
            update_country(c, opinions.get(c["id"]), reports[c["id"]], old["asOf"], iso(now)[:10])
            if selection:
                c["selection"] = selection[c["id"]]
            after = round(sum(c[d]*out["weights"][d] for d in DIMS), 8)
            c["trend"] = "up" if after > before else "down" if after < before else "flat"
            reviewed[c["id"]] = {"card": deepcopy(c)}
        done.update(reviewed)
        used.append(model)
    cards[:] = [done[c["id"]]["card"] for c in cards]
    supported = sum(bool(c["reviewSources"]) for c in cards)
    totals = {c["id"]: round(sum(c[d] * weights[d] for d in DIMS), 2) for c in cards}
    directly_cited = sum(c["evidenceCoverage"]["cited"] > 0 for c in cards)
    if supported < 15 or (selection and directly_cited < 15):
        raise DraftError("Insufficient country evidence")
    day = iso(now)[:10]
    out.pop("confidence", None)
    out["evidenceCoverage"] = dict(countriesWithReports=supported, countriesWithCitations=directly_cited,
                                   cited=sum(c["evidenceCoverage"]["cited"] for c in cards), total=len(cards)*len(DIMS))
    out.update(asOf=iso(now),
               method="Automated review every five days of six weighted dimensions. Each move requires a dated source and is limited to one point. Coverage counts dimensions cited in this review. Earlier sources are historical context.",
               review={"by": ", ".join(dict.fromkeys(used)), "date": day, "status": "Automated, no human review"})
    out["history"] = [*[h for h in old.get("history", []) if h.get("d") != day][-51:],
                      {"d": day, "o": totals, "dimensions": score_baseline(cards), "weights": dict(weights)}]
    moves = sum(len(c["revisedDimensions"]) for c in cards)
    out["changes"] = [*old.get("changes", [])[-51:], {"d": day, "text":
        f"At publication, reviewed 20 economies. {supported} with reports, {directly_cited} with dimension citations. {moves} dimension changes."}]
    return out


SOUTH_SUDAN_ONLY = re.compile(r"^(?!.*(?<!South )(?<!South-)\bSudan).*\bSouth[ -]Sudan", re.I)


def newest(rows):
    """The latest report that can stand alone, as a line that names its publisher. The Sudan file also holds South Sudan, and a
    headline about South Sudan alone would explain Sudan's level with the wrong country."""
    rows = [r for r in rows if not SOUTH_SUDAN_ONLY.search(r["title"])] or rows
    row = max([r for r in rows if not levels.is_estimate(r)] or rows, key=lambda r: (levels.strong(r), r["publishedAt"]))
    # A maritime notice opens with its office's name: "UKMTO #281 · Attack", never "UKMTO: UKMTO #281".
    return row["title"] if row["title"].startswith(row["publisher"] + " ") else f"{row['publisher']}: {row['title']}"


def check_lines(result, cited_rows, models, store):
    """Second reading of the new theatre lines against the reports they cite. A faulty line is corrected, or gives way to
    the newest cited headline."""
    reports, items = [], []
    for key, rows in cited_rows.items():
        first = len(reports) + 1
        reports += rows
        items.append((key, result[key]["line"], list(range(first, first + len(rows)))))
    for key, (problem, fix) in facts.verify(models, items, reports, store).items():
        good = fix and len(fix) <= 300 and levels.grounded(fix, cited_rows[key])
        print(f"::notice::{key} line {'corrected' if good else 'replaced'}: {problem}")
        result[key]["line"] = fix if good else newest(cited_rows[key])
    rewrite_headlines(result, cited_rows, models, store)


def rewrite_headlines(result, cited_rows, models, store):
    """A theatre whose line failed the checks shows a bare headline, which says nothing of where things stand. Ask once more
    for a line on those theatres only, and read it twice like the others. The headline stays if that fails too."""
    bare = {key: rows for key, rows in cited_rows.items() if result[key]["line"] == newest(rows)}
    if not bare:
        return
    data = {key: [{k: r[k] for k in ("publisher", "publishedAt", "title", "note")} for r in rows]
            for key, rows in bare.items()}
    try:
        text, _ = models.complete(
            "For each theatre write one line on where things stand now, for a news-risk site: what has happened over the days these reports "
            "cover and what holds today, at most 280 characters. Do not repeat one headline. Use only these reports, and only numbers that "
            "appear in them. Name the publisher of anything only one side claims.\n"
            'Reply as {"lines":{"levant":"..."}}\nTheatres: ' + json.dumps(data, ensure_ascii=False), max_tokens=4000, task="note")
        replies = extract_json(text).get("lines")
    except DraftError as error:
        print(f"::notice::Headlines kept as theatre lines: {str(error)[:160]}")
        return
    reports, items = [], []
    for key, rows in bare.items():
        line = tidy(replies.get(key), 300) if isinstance(replies, dict) else ""
        if line and levels.grounded(line, rows):
            first = len(reports) + 1
            reports += rows
            items.append((key, line, list(range(first, first + len(rows)))))
    faults = facts.verify(models, items, reports, store)
    for key, line, _ in items:
        if key not in faults:
            result[key]["line"] = line
            print(f"::notice::{key} line rewritten in place of a headline")


# Everyday lawmaking and share closes: the only serious-graded news that says nothing on calm. Anything not plainly one of these blocks it.
# The whole headline has to read that way, so a second clause ("... closes lower as Hormuz blockade bites") blocks calm.
ROUTINE = re.compile(r"(?:[\w' ]{2,30}?:? )?(?:parliament|shura council|council of representatives|national assembly|cabinet|mps|lawmakers) "
                     r"(?:approves?|backs?|pass(?:es)?|debates?|votes? on|discuss(?:es)?) [\w ,%'’-]*"
                     r"\b(?:weekends?|working week|holidays?|customs|tax(?:es)?|vat|pensions?|salar(?:y|ies)|school\w*|housing|traffic law)\b[\w ,%'’-]*"
                     r"|(?:[\w' ]{2,30}: )?[\w' ]{0,30}\b(?:all share index|boursa(?: \w+)?|bourse|stock (?:market|exchange))(?: index)? closes? (?:marginally |slightly |sharply |broadly )?(?:higher|lower|flat|up|down)", re.I)
TURN = re.compile(r"\b(?:after|as|amid|following|while|during|ahead of|despite|when|before|over)\b", re.I)
GRAVE = re.compile(r"\b(?:war|wars|wartime|hostage\w*|kidnap\w*|abduct\w*|gunm[ae]n|shot|shoot\w*|curfew\w*|fires?|blockade\w*|air ?strikes?|iran\w*|irgc|israel\w*|houthi\w*|attack\w*|strikes?|struck|missiles?|drones?|projectiles?|air ?space|sirens?|debris|alert\w*|"
                   r"kill\w*|dead|dies|deaths?|injur\w*|wounded|casualt\w*|arrest\w*|detain\w*|plot\w*|troops|military|milit\w+|emergency|evacuat\w*|"
                   r"unrest|protest\w*|riot\w*|clash\w*|explo\w+|blast\w*|bomb\w*|threat\w*|terror\w*|security|suspend\w*|clos(?:ed|ure)|shut\w*)\b", re.I)


def alarming(row):
    """A serious report blocks calm unless it is plainly routine: Bahrain once lost its rating to a vote on a three-day weekend."""
    severity, title = row.get("severity") or 0, row.get("title") or ""
    routine = ROUTINE.fullmatch(title.strip()) and not TURN.search(title) and not GRAVE.search(f"{title} {row.get('note') or ''}")
    return severity >= 4 or severity == 3 and not routine


CONDEMNS = re.compile(r"\b(?:condemn\w*|denounc\w*)\b", re.I)


def harmful(row):
    """A report of harm where it is filed. A country that condemns an attack is not where it happened: Qatar lost its rating over
    words on the tanker Al Shamal, hit in Hormuz."""
    text = f"{row.get('title') or ''}"
    if CONDEMNS.search(text):
        return False
    return (row.get("severity") or 0) >= 4 or row.get("severity") == 3 and bool(GRAVE.search(text) or alarm_level(text) > 1)


class NoSecondReading(DraftError):
    """A level would rise and nobody has checked it: the whole review waits for the next try."""


def second_reading(priors, proposals, evidence, models, now, rescaled=False):
    """A level rises to 3 or more only when a stronger model, given the same reports and not told of the first answer, rates
    the place at least as high. One reading has raised a level on good news, and a level once raised stays for five days.

    Returns {key: level} for the rises that were put to it. On a new scale there is no level to rise from, so the stronger
    reading takes the place of the first. Without an answer the whole review waits for the next try: NoSecondReading."""
    due = [key for key, proposal in proposals.items() if key in priors
           and levels.raises(priors[key], proposal, {row["id"]: row for row in evidence.get(key) or []}, now)]
    if not due:
        return {}
    try:
        text, _ = models.complete(levels.build_prompt(evidence, due), max_tokens=24000, task="second")
        reply = levels.read_reply(text, due)
    except DraftError as error:
        raise NoSecondReading(f"No second reading: {error}") from error
    found = {key: (reply.get(key) or {"level": 0}).get("level") for key in due}
    if missing := [key for key, level in found.items() if level is not None and (type(level) is not int or not 1 <= level <= 5)]:
        raise NoSecondReading(f"No second reading of {', '.join(missing)}")
    if rescaled:   # where it finds nothing to rate, the first answer is the only one on this scale
        proposals.update({key: reply[key] for key, level in found.items() if level})
        return {}
    found = {key: level or 1 for key, level in found.items()}   # null: nothing to rate
    print("Second reading: " + ", ".join(f"{key} {proposals[key]['level']}>{level}" for key, level in found.items()))
    return found


def state_levels(old, evidence, models, now, used, store, snapshot, campaign=None):
    """The countries on the map, rated on the theatre criteria in the same review, so the two can never disagree."""
    text, model = models.complete(levels.build_prompt(evidence, levels.STATE_IDS), max_tokens=24000, task="analysis")
    proposals = levels.read_reply(text, levels.STATE_IDS)
    used.append(model)
    out, kept, cited = {}, {}, {}
    second = second_reading({key: old.get(key) or {} for key in levels.STATE_IDS}, proposals, evidence, models, now,
                            snapshot.get("levelsMethod", levels.METHOD) != levels.METHOD)
    for key in levels.STATE_IDS:
        prior, rows = deepcopy(old.get(key) or {}), evidence.get(key) or []
        lookup = {row["id"]: row for row in rows}
        proposal = proposals.get(key)
        answered = isinstance(proposal, dict)
        proposal = proposal if answered else {}
        assessed = levels.decide(prior, proposal, lookup, 0, now, second.get(key))
        claim = proposal.get("level")
        # Calm needs the model to have read the reports and found nothing, not a missing or a rejected answer. Level 1 says
        # that nothing happened, so it needs no second source: Qatar went unrated over one report of its cabinet's words.
        refs = assessed["refs"] or (levels.cited(proposal.get("refs"), lookup) if claim == 1 else [])
        calm = bool(answered and rows and (claim == 1 and refs or claim is None and not any(alarming(row) for row in rows)))
        if calm and not assessed["level"]:
            assessed.update(level=1, reasons=["criterion 1 met"])
        level = assessed["level"]
        harm = [row for row in refs if harmful(row)] if level == 1 else []   # calm cannot rest on a report of harm, nor be kept in the face of one
        if harm:   # so it is not calm, and nothing worse was found: isolated incidents
            level = 2 if levels.evidence_ok(harm) else None
            assessed.update(level=level, reasons=["criterion 2 met"])
        if level is None:   # nothing to rate it on, which is not calm: its last rating stands, under its own date, while the page still shows it
            at = _parse_ts(prior.get("assessedAt"))
            own = prior.get("own", prior.get("level"))
            if prior.get("level") and at and now - at < timedelta(days=3) and not (harm and own == 1):
                kept[key] = dict(prior, level=own, own=own, kept=True, line=levels.KEPT if own == 1 else prior.get("line", ""), trend="flat")
                kept[key].pop("underFire", None)
            elif campaign and levels.strait_floor(key, snapshot):
                # Under a campaign a country must not leave the map over a report that fails the evidence rule.
                kept[key] = dict(level=1, own=1, unconfirmed=True, lastMet=assessed["lastMet"], assessedAt=iso(now),
                                 line=levels.UNCONFIRMED, reasons=["not yet confirmed"], refs=[], trend="flat")
            continue
        if assessed["reasons"] and assessed["reasons"][0].startswith("held at"):   # today's lesser reports do not describe it
            met, refs = _parse_ts(assessed["lastMet"][str(level)]), []
            when, shown = f"{met.day} {met:%b}", prior.get("refs", [])
            line = f"Held at {level} on incidents up to {when}." if level > 1 else levels.QUIET if calm else f"Rated calm on {when}; not rated again since."
        elif level == 1:
            line, refs, shown = levels.QUIET, [], []
        elif harm:
            line, refs = newest(harm), []
            shown = [source(r) for r in harm]
        else:
            line, shown = levels.optional_fields(proposal, lookup)["line"] or newest(refs), [source(r) for r in refs]
        out[key] = dict(level=level, lastMet=assessed["lastMet"], assessedAt=iso(now), line=line,
                        reasons=assessed["reasons"], refs=shown, trend="flat")
        if refs:
            cited[key] = refs
        if prior.get("changedAt"):
            out[key].update(prev=prior["prev"], changedAt=prior["changedAt"])
    if len(out) < len(levels.STATE_IDS) - 2:
        raise DraftError("Insufficient country evidence")
    if cited:
        check_lines(out, cited, models, store)
    out.update(kept)
    levels.with_strait(out, snapshot, now, old)
    return out


def regional(snapshot, evidence, models, now, store=None, campaign=None):
    """Run the published criteria against the live baseline. Never copy shadow levels."""
    old = snapshot["theatres"]
    # Levels set under an earlier scale are not held or compared: the first review on a new scale starts clean.
    rescaled = snapshot.get("levelsMethod") != levels.METHOD
    if set(old) != set(levels.THEATRE_IDS):
        raise DraftError("Incomplete theatre baseline")
    result, used, cited_rows, proposed, priors = {}, [], {}, {}, {}
    for start in range(0, len(old), levels.BATCH):
        keys = levels.THEATRE_IDS[start:start+levels.BATCH]
        text, model = models.complete(levels.build_prompt(evidence, keys), max_tokens=24000, task="analysis")
        proposals = levels.read_reply(text, keys)
        used.append(model)
        for key in keys:
            proposed[key] = proposals[key]
            prior = priors[key] = deepcopy(old[key])
            if "own" in prior:   # raised between reviews by the strait: judge it on its own level again
                prior.update(level=prior.pop("own"), line="", refs=[], reasons=[])
            if rescaled:
                prior["lastMet"] = {}
            if "lastMet" not in prior:
                prior["lastMet"] = {str(prior["level"]): snapshot["updated"]}
    second = second_reading(priors, proposed, evidence, models, now, rescaled)
    for key, prior in priors.items():
        lookup = {row["id"]: row for row in evidence[key]}
        assessed = levels.decide(prior, proposed[key], lookup, levels.chokepoint_floor(key, snapshot), now, second.get(key))
        refs = assessed.pop("refs")
        if not refs or assessed["level"] is None:
            result[key] = dict(prior, basis="structural", assessedAt=prior.get("assessedAt", snapshot["updated"]))
            continue
        new = assessed["level"]
        line = levels.optional_fields(proposed[key], lookup)["line"] or newest(refs)
        cited_rows[key] = refs
        result[key] = dict(level=new, lastMet=assessed["lastMet"], assessedAt=iso(now),
                           line=line, reasons=assessed["reasons"], refs=[source(r) for r in refs],
                           trend="flat" if rescaled else "up" if new > prior["level"] else "down" if new < prior["level"] else "flat")
    if sum(v.get("assessedAt") == iso(now) for v in result.values()) < len(result) * 3 // 4:
        raise DraftError("Insufficient regional evidence")
    states = {} if rescaled else deepcopy(snapshot.get("states") or {})
    asked = any(k in evidence for k in levels.STATE_IDS)
    if asked:
        try:
            states = state_levels(states, evidence, models, now, used, store or {}, snapshot, campaign)
        except DraftError as error:   # the theatres stand on their own; the countries keep their last ratings
            if rescaled or isinstance(error, NoSecondReading):   # none is on the new scale, or a rise waits unread: try the review again
                raise
            print(f"::warning::Country levels kept: {str(error)[:160]}")
    check_lines(result, cited_rows, models, store or {})
    if states:
        levels.roll_up(result, states, {} if rescaled else old, now)
        for key in levels.MEMBERS:
            new, was = result[key]["level"], old[key]["level"]
            result[key]["trend"] = "flat" if rescaled else "up" if new > was else "down" if new < was else "flat"
    if rescaled:
        for row in result.values():
            row.pop("prev", None)
            row.pop("changedAt", None)
        snapshot = dict(snapshot, levelsMethod=levels.METHOD, levelsMethodAt=iso(now))
    return dict(snapshot, theatres=result, **({"states": states} if asked else {}), levelsAssessedAt=iso(now), levelsModel=", ".join(dict.fromkeys(used)))


LASTING = """This text stays on the site for several days, so describe the situation, not the day: no daily price, no count that
changes from day to day, and no "today" or "this week". Give the date of an event you mention.
"""


def profile_prompt(profiles, reports):
    data = {}
    for key, prof in profiles.items():
        data[key] = {"name": prof.get("name"), "prior": {k: prof.get(k) for k in
                     ("summary", "politics", "exposure", "watch", "keyActors", "whatMoves")},
                     "priorEconomyNote": (prof.get("economy") or {}).get("notes"),
                     "reports": [{k: v for k, v in r.items() if k != "url"} for r in reports.get(key, [])]}
    return ISSUER_RULES + """Update each country profile from the past week's reports. Write for investors, risk analysts and
shipping or energy desks. Use only the reports given; keep a prior judgment when the reports do not change it.
Where competingExportReports is set, separate dates and terminals and flag uncertain volumes.
Do not conclude that national exports have halted, resumed or continued unchanged.
Every number you write must appear in the reports you cite. For each country return:
- summary: two or three plain sentences, at most 480 characters, on where the country stands now and why it matters;
- politics: one sentence, at most 200 characters;
- exposure: hormuz and redsea each starting with high, medium, low or none; oilPrice starting with benefits, mixed
  or hurt; then a colon and a short reason, at most 160 characters each. Explain the link to this country's
  shipping or oil receipts/import costs. Preserve attribution. An attack near a port does not establish a loss
  of exports. A price rise need not increase receipts if volumes fall. Omit a channel without fresh support;
- exposureRefs: for each exposure reassessed above, list only the local report IDs supporting that channel.
  Include these IDs in refs too. Never cite a report about diplomacy alone as evidence of energy dependence;
- watch: three or four short items, at most 110 characters each, to watch in the coming weeks;
- actors: the stance of every prior key actor by its position in the prior list (0 first), at most 150 characters;
- offices: only for a prior key actor whose office has changed hands or whose role has changed, by the same position, the
  person or body now in that place: name (with the title) and role, both as the reports have them. Otherwise empty;
- moves: a why for every prior "what moves it" row by its position, at most 200 characters;
- economyNote: at most 240 characters on the economy, or empty if the reports say nothing new;
- refs: the report ids you relied on.
Return exactly {"profiles":{"AE":{"summary":"...","politics":"...","exposure":{"hormuz":"high: ..."},
"exposureRefs":{"hormuz":[1]},"watch":["..."],"actors":{"0":"..."},"offices":{"1":{"name":"Prime Minister ...","role":"..."}},"moves":{"0":"..."},"economyNote":"","refs":[1]}}}
""" + LASTING + """Profiles and evidence: """ + json.dumps(data, ensure_ascii=False)


OFFICE = re.compile(r"\b(?:King|Emir|Sultan|President|PM|Prime Minister|Crown Prince|FM|Minister|Supreme Leader|Gen)\b")
NOT_NAMES = frozenset("""king emir sultan president pm prime minister crown prince fm foreign defence defense finance interior supreme leader
gen general caretaker acting interim deputy sheikh sheikha dr mr mrs governor speaker chief of the and al el bin bint ben ibn""".split())


def name_words(name):
    """The words that identify a person: no title, no particle and nothing in brackets."""
    words = re.sub(r"\b(?:al|el)-", "", re.sub(r"\([^)]*\)", " ", str(name)).casefold())
    return [w for w in re.findall(r"[^\W\d_][\w'’-]*", words) if w not in NOT_NAMES]


def rename_actors(prof, offices, refs):
    """Put the person now in office in place of a key actor who left it. The name must be in the cited reports. Only an entry
    that names an office holder can change, and the newcomer's own entry, if there is one, goes."""
    actors = prof.get("keyActors") or []
    text = set(re.findall(r"\w+", " ".join(f"{r['title']} {r.get('note') or ''}" for r in refs).casefold()))
    moved = []
    for index, new in offices.items() if isinstance(offices, dict) else ():
        if not (str(index).isdigit() and int(index) < len(actors) and isinstance(new, dict)):
            continue
        name, role, row = tidy(new.get("name"), 80), tidy(new.get("role"), 90), actors[int(index)]
        words = name_words(name)
        if role and len(words) >= 2 and set(re.findall(r"\w+", words[-1])) <= text and OFFICE.search(str(row.get("name"))):
            moved.append((row, words, name, role))
    changing = [row for row, *_ in moved]   # in a reshuffle the newcomer's old entry gets its own successor
    for row, words, name, role in moved:
        actors[:] = [a for a in actors if any(a is c for c in changing) or not set(words) <= set(name_words(a.get("name")))]
        row.update(name=name, role=role)


# A topical floor for a model citation. It cannot verify the direction or size of a financial effect.
EXPOSURE_TOPIC = {
    "hormuz": re.compile(r"\b(?:Hormuz|Persian Gulf|Arabian Gulf|Gulf of Oman|Fujairah|Basra|Ras Laffan|Jubail)\b", re.I),
    "redsea": re.compile(r"\b(?:Red Sea|Bab[ -](?:el[ -]|al[ -])?Mand[ae]b|Suez|Aqaba|Yanbu|Hodeidah|Ras Isa)\b", re.I),
    "oilPrice": re.compile(r"\b(?:oil|crude|petroleum|fuel|Brent|WTI|OPEC)\b", re.I),
}
OIL_CHANNEL = re.compile(r"\b(?:prices?|revenues?|receipts?|exports?|imports?|bill|costs?|budget|fiscal|demand|supply)\b", re.I)


def exposure_topic(key, text):
    if not EXPOSURE_TOPIC[key].search(text):
        return False
    if key == "oilPrice":
        return bool(OIL_CHANNEL.search(text))
    # A canal authority meeting or local recycling of ship waste need not affect transit.
    return bool(re.search(r"\b(?:shipping|ships?(?! waste)|tankers?|vessels?|freight|maritime|transits?|ports?|"
                          r"blockade|traffic|cargo|carriers?|lng|crude|pipeline|exports?|imports?|rerout\w*)\b", text, re.I))


# Country tags include groups, people and foreign reactions. Those alone do not show
# domestic exposure. Require the country or a local asset in the same headline clause.
REACTION = re.compile(
    r"\b(?:condemn\w*|denounc\w*|warn\w*|express\w*|urge[sd]?|call[s]? for|welcome[sd]?|"
    r"claims?|claimed|reportedly|alleg\w*|unverified|den(?:y|ies|ied)|says?|said|accus\w*|threat\w*)\b", re.I)
CLOSURE = re.compile(r"\b(?:clos(?:e[sd]?|ing|ures?)|halt\w*|stop\w*|shut\w*|block\w*|suspend\w*|suspension|cease[sd]?|zero)\b", re.I)
RECOVERY = re.compile(r"\b(?:reopen\w*|resum\w*|resumption|restor\w*|restart\w*)\b", re.I)
UNCERTAIN = re.compile(r"\b(?:no|not|never|may|might|could|would|if|risk\w*|plan\w*|avoid\w*)\b", re.I)
EXPORT = re.compile(r"\bexport(?:s|ing|ed)?\b", re.I)
TOTAL = re.compile(r"\b(?:all|entire\w*|full\w*|total\w*|complete\w*|zero)\b", re.I)


def direct_exposure(country, key, title):
    if not EXPOSURE_TOPIC[key].search(title) or REACTION.search(title) or profile_export_state(title) == "counterclaim":
        return False
    gaz = load_gazetteer()
    if not gaz:
        return False
    for clause in re.split(r"[;|:]|,\s+|\s+(?:as|while|amid|after)\s+", title, flags=re.I):
        if not exposure_topic(key, clause):
            continue
        for _, kind, name in gaz.scan(clause):
            if kind == "c" and name == country:
                return True
            if kind == "e":
                entity = gaz.entities[name]
                if (entity["type"] in {"port", "terminal", "chokepoint", "company", "infrastructure", "vessel"}
                        and entity.get("countries") == [country]):
                    return True
    return False


def channel_source(row, country, key, now):
    stamp = parse_time(row.get("publishedAt"))
    return (stamp and now - REPORT_WINDOW <= stamp <= now and moderation_url(row.get("url"))
            and levels.strong(row) and direct_exposure(country, key, row.get("title") or ""))


def disputed_flow(text, rows):
    return (any(row.get("competingExportReports") for row in rows)
            and (CLOSURE.search(text) or RECOVERY.search(text) or re.search(r"\b(?:continu\w*|uninterrupted|unaffected|unchanged|disrupt\w*)\b", text, re.I))
            and re.search(r"\b(?:export\w*|shipments?|shipping|flow\w*|loading\w*|cargo\w*|output|sales|oil|crude|petroleum)\b", text, re.I))


def supported_exposure(text, rows):
    if disputed_flow(text, rows) or not levels.grounded(text, rows):
        return False
    # A vessel incident alone does not establish a closure or a halt to national exports.
    # Do not assemble a change of state from unrelated sentences, denials or hypotheticals.
    for change in (CLOSURE, RECOVERY):
        if change.search(text) and not any(
                change.search(r["title"]) and not UNCERTAIN.search(r["title"])
                and (not EXPORT.search(text) or EXPORT.search(r["title"]))
                and (not TOTAL.search(text) or TOTAL.search(r["title"])) for r in rows):
            return False
    return True


def profile_exposures(prof, opinion, refs, now):
    """Map each reason only to explicitly cited local evidence. A carry never resets its evidence clock."""
    listed = {r["id"]: r for r in refs}
    proposals = opinion.get("exposure") if isinstance(opinion.get("exposure"), dict) else {}
    links = opinion.get("exposureRefs") if isinstance(opinion.get("exposureRefs"), dict) else {}
    prior = prof.get("exposure") if isinstance(prof.get("exposure"), dict) else {}
    evidence = prof.get("exposureEvidence") if isinstance(prof.get("exposureEvidence"), dict) else {}
    review = prof.get("review") or {}
    withdrawn = review.get("status") == PROFILE_WITHDRAWN and review.get("withdrawalScope") != "channels"
    values, provenance = {}, {}
    for key, labels in EXPOSURE_WORDS.items():
        old = evidence.get(key) if isinstance(evidence.get(key), dict) else {}
        status = "withdrawn" if old.get("status") == "withdrawn" or (withdrawn and not old) else "unavailable"
        meta = provenance[key] = {"status": status, "reviewedOn": iso(now)[:10], "refs": []}
        text = tidy(proposals.get(key), 180)
        valid = re.match(r"^([a-z]+)\s*[:—–-]\s*\S", text, re.I)
        if text and not (valid and valid[1].lower() in labels):
            continue
        ids = links.get(key)
        rows = levels.cited(ids, listed)
        if (text and rows and len(rows) == len(ids)
                and all(channel_source(r, prof.get("id"), key, now) for r in rows)
                and supported_exposure(text, rows)):
            values[key] = text
            meta.update(status="cited", basisAt=iso(now), supportedOn=max(r["publishedAt"][:10] for r in rows),
                        refs=[dict(source(r), origin=r.get("origin") or r["publisher"]) for r in rows])
        elif status != "withdrawn" and isinstance(prior.get(key), str) and prior[key].strip():
            if disputed_flow(prior[key], refs):
                continue
            values[key] = prior[key]
            meta.update(status="carried", refs=old.get("refs") or [])
            basis = _parse_ts(old.get("basisAt") if old else prof.get("assessedAt") or prof.get("asOf"))
            if basis and basis <= now:
                meta["basisAt"] = iso(basis)
            if meta["refs"] and old.get("supportedOn"):
                meta["supportedOn"] = old["supportedOn"]
    prof.update(exposure=values, exposureEvidence=provenance)


def update_profile(prof, opinion, rows, now, model):
    """Apply one country's reply to its profile in place. Returns True when the profile was reviewed.

    A field changes only when it is well formed and every number in it appears in the cited reports; any other
    field is cleared or marked as carried for exposure. Only a summary grounded in cited reports counts as reviewed.
    """
    if not isinstance(opinion, dict):
        return False
    refs = levels.cited(opinion.get("refs"), {r["id"]: r for r in rows})
    ok = lambda text: bool(text) and not disputed_flow(text, rows) and levels.grounded(text, refs)
    summary = tidy(opinion.get("summary"), 520)
    if not (refs and ok(summary)):
        return False
    clear_profile_analysis(prof)
    prof["summary"] = summary
    profile_exposures(prof, opinion, refs, now)
    politics = tidy(opinion.get("politics"), 220)
    if ok(politics):
        prof["politics"] = politics
    watch = [tidy(x, 120) for x in opinion.get("watch") or [] if isinstance(x, str)]
    watch = [x for x in watch if ok(x)][:4]
    if len(watch) >= 2:
        prof["watch"] = watch
    for field, source, limit in (("stance", "actors", 160), ("why", "moves", 220)):
        rows_out = prof.get("keyActors" if source == "actors" else "whatMoves") or []
        given = opinion.get(source) if isinstance(opinion.get(source), dict) else {}
        for index, text in given.items():
            text = tidy(text, limit)
            if str(index).isdigit() and int(index) < len(rows_out) and isinstance(rows_out[int(index)], dict) and ok(text):
                rows_out[int(index)][field] = text
    rename_actors(prof, opinion.get("offices"), refs)
    note = tidy(opinion.get("economyNote"), 260)
    if ok(note):
        prof.setdefault("economy", {})["notes"] = note
    prof["sources"] = [{"t": f"{r['publisher']}: {r['title']}", "url": r["url"]} for r in refs]
    prof.update(asOf=f"{now.day} {now:%b %Y}", assessedAt=iso(now), method=PROFILE_METHOD,
                review={"by": model, "date": iso(now)[:10], "status": "Automated, no human review"})
    return True


def profile_due(prof, now):
    """A week after its last review, or at once when that review followed older rules, but not within a few hours of a try
    that produced nothing usable."""
    done, tried = _parse_ts(prof.get("assessedAt")), _parse_ts(prof.get("triedAt"))
    current = done and done <= now and now - done < PROFILE_INTERVAL and prof.get("method") == PROFILE_METHOD
    withdrawn = (prof.get("review") or {}).get("status") == PROFILE_WITHDRAWN
    return (withdrawn or not current) and not (tried and tried <= now and now - tried < PROFILE_RETRY)


def profiles(rows, reports, models, now):
    """Review the country profiles that are due, in batches, oldest first. Returns new rows; unreviewed profiles keep
    their text. When a later batch fails or time runs out, the batches already reviewed are kept."""
    out = deepcopy(rows)
    by_id = {key: prof for key, prof in out if isinstance(prof, dict)}
    if not by_id:
        raise DraftError("No country profiles")
    keys = sorted((k for k, prof in by_id.items() if profile_due(prof, now)), key=lambda k: by_id[k].get("assessedAt") or "")
    for key in keys:
        if not reports.get(key):
            by_id[key]["triedAt"] = iso(now)
    keys = [k for k in keys if reports.get(k)]
    reviewed = 0
    for start in range(0, len(keys), PROFILE_BATCH):
        batch = {k: by_id[k] for k in keys[start:start+PROFILE_BATCH]}
        try:
            text, model = models.complete(profile_prompt(batch, reports), max_tokens=12000, task="analysis")
        except NoReply as error:
            if not start:   # these wait like any other failed try, so the next run starts with the rest
                for prof in batch.values():
                    prof["triedAt"] = iso(now)
                error.kept = out
                raise
            print(f"::notice::Profile review stopped after {start} of {len(keys)}: {str(error)[:160]}")
            break
        for prof in batch.values():
            prof["triedAt"] = iso(now)
        try:
            replies = extract_json(text).get("profiles")
        except DraftError as error:
            print(f"::warning::Profiles {', '.join(batch)} kept: {str(error)[:160]}")
            continue
        for key, prof in batch.items():
            reviewed += update_profile(prof, (replies if isinstance(replies, dict) else {}).get(key), reports[key], now, model)
    if len(keys) > reviewed:
        print(f"::warning::{len(keys) - reviewed} of {len(keys)} country profiles due were not updated")
    return out


def context_prompt(theatres, evidence):
    data = {key: {"prior": {k: th.get(k) for k in ("deskView", "actors")},
                  "reports": [{k: r[k] for k in ("id", "publisher", "publishedAt", "grade", "title", "note")}
                              for r in evidence.get(key, [])[:20]]} for key, th in theatres.items()}
    return """Update the context for each regional theatre from the past week's reports. Write for investors,
risk analysts and shipping or energy desks. Use only the reports given; keep a prior judgment the reports do not
change. Every number you write must appear in the reports you cite. For each theatre return:
- view: two plain sentences, at most 420 characters: the overall judgment now and why, with a confidence word;
- actors: every prior actor by position in the prior list (0 first), rewritten in your own words, each with aims,
  redlines and leverage of at most 150 characters; leave out an actor that no longer matters;
- question: one question that every item in views answers differently, at most 140 characters and ending in a question
  mark. Prefer reports that answer the same question. When they cover different events, return an empty string;
- views: two or three readings from different reports: ref (one report id), view (at most 200 characters, the claim
  that report makes), stance (hawkish when the report points to more force, dovish when it points to restraint or
  talks, market when it is about prices or trade, otherwise neutral; judge the report, never the outlet), supports
  (base, esc, settle or none), confidence (low, moderate or high);
- refs: the report ids you relied on.
""" + LASTING + """Return exactly {"theatres":{"gulf":{"view":"...","actors":{"0":{"aims":"...","redlines":"...","leverage":"..."}},
"question":"","views":[{"ref":1,"view":"...","stance":"market","supports":"base","confidence":"moderate"}],"refs":[1]}}}
Theatres and evidence: """ + json.dumps(data, ensure_ascii=False)


def update_context(th, opinion, rows, now):
    """Apply one theatre's reply in place. Returns True when its overall view was rewritten from cited reports."""
    if not isinstance(opinion, dict):
        return False
    lookup = {r["id"]: r for r in rows}
    refs = levels.cited(opinion.get("refs"), lookup)
    view = tidy(opinion.get("view"), 440)
    if not (refs and view and levels.grounded(view, refs)):
        return False
    th["deskView"] = view
    actors, kept = th.get("actors") or [], []
    for index, update in (opinion.get("actors") or {}).items() if isinstance(opinion.get("actors"), dict) else ():
        if not (str(index).isdigit() and int(index) < len(actors) and isinstance(update, dict)):
            continue
        fields = {f: tidy(update.get(f), 170) for f in ("aims", "redlines", "leverage")}
        fields = {f: t for f, t in fields.items() if t and levels.grounded(t, refs)}
        if "aims" in fields:
            kept.append({"name": actors[int(index)].get("name"), **fields})
    # An actor the review did not restate is dropped rather than left with older analysis.
    th["actors"] = kept
    views = []
    for item in opinion.get("views") or []:
        row = lookup.get(item.get("ref")) if isinstance(item, dict) and type(item.get("ref")) is int else None
        text = tidy(item.get("view"), 220) if row else ""
        if not (text and levels.grounded(text, [row]) and item.get("stance") in STANCES
                and item.get("supports") in SUPPORTS and item.get("confidence") in ("low", "moderate", "high")):
            continue
        if any(v["url"] == row["url"] for v in views):
            continue
        views.append({"who": row["publisher"], "view": text, "url": row["url"], "stance": item["stance"],
                      "supports": item["supports"], "confidence": item["confidence"],
                      "evidence": tidy(row["title"], 200)})
    if len(views) >= 2:
        th["disagree"] = views[:3]
        # Views are set against one another only when the reply names the question they share.
        question = tidy(opinion.get("question"), 160)
        if question.endswith("?") and levels.grounded(question, refs):
            th["question"] = question
        else:
            th.pop("question", None)
    th.update(asOf=f"{now.day} {now:%b %Y}", assessedAt=iso(now))
    return True


def context_due(theatres, now):
    """The theatres whose context is a week old, or that the last round left out. One left out is tried once a day."""
    stamps = {k: _parse_ts(t.get("assessedAt")) for k, t in theatres.items() if isinstance(t, dict)}
    newest_round = max((s for s in stamps.values() if s), default=None)
    out = []
    for key, stamp in stamps.items():
        tried = _parse_ts(theatres[key].get("triedAt"))
        if (not stamp or now - stamp >= CONTEXT_INTERVAL or newest_round - stamp > CONTEXT_RETRY) \
                and not (tried and now - tried < CONTEXT_RETRY):
            out.append(key)
    return out


def context(doc_ctx, evidence, models, now, kept=None, due=None):
    """Review the context of the theatres in ``due``, or of all. Returns a new context document. ``kept`` works as in countries()."""
    out = deepcopy(doc_ctx)
    kept = deepcopy(kept) if (kept or {}).get("asOf") == doc_ctx.get("asOf") else {"asOf": doc_ctx.get("asOf"), "theatres": {}, "used": []}
    theatres = out.get("theatres") if isinstance(out.get("theatres"), dict) else {}
    wanted = [k for k, th in theatres.items() if isinstance(th, dict) and (due is None or k in due)]
    keys = [k for k in wanted if evidence.get(k)]
    done, used = kept["theatres"], kept["used"]
    for start in range(0, len(keys), CONTEXT_BATCH):
        batch = {k: theatres[k] for k in keys[start:start+CONTEXT_BATCH] if k not in done}
        if not batch:
            continue
        try:
            text, model = models.complete(context_prompt(batch, evidence), max_tokens=12000, task="analysis")
        except NoReply as error:
            error.kept = kept if done else None
            raise
        used.append(model)
        replies = extract_json(text).get("theatres") or {}
        for key, th in batch.items():
            cited = update_context(th, replies.get(key), evidence[key], now)
            done[key] = {"theatre": deepcopy(th), "cited": cited}
    theatres.update({key: row["theatre"] for key, row in done.items() if key in theatres})
    reviewed = sum(row["cited"] for row in done.values())
    if len(wanted) > len(theatres) // 2 and reviewed < max(1, len(theatres) // 2):
        raise DraftError(f"Only {reviewed} of {len(theatres)} theatres had cited reports")
    for key in wanted:
        if (done.get(key) or {}).get("cited"):
            theatres[key].pop("triedAt", None)
        else:
            theatres[key]["triedAt"] = iso(now)
    if not reviewed:
        return out
    out.update(asOf=iso(now)[:10], review={"by": ", ".join(dict.fromkeys(used)), "date": iso(now)[:10],
                                          "status": "Automated, no human review"})
    return out


def choke_evidence(buckets, key):
    rows, seen = [], set()
    for theatre in CHOKE_THEATRES[key]:
        for row in buckets.get(theatre, []):
            key_ = row["title"] if levels.is_estimate(row) else row["url"]   # one tracker, several figures, one address
            if key_ not in seen:
                seen.add(key_)
                rows.append(row)
    rows.sort(key=lambda r: r["publishedAt"], reverse=True)
    counts, reports = [r for r in rows if levels.is_estimate(r)], [r for r in rows if not levels.is_estimate(r)][:24]
    return [dict(r, id=i) for i, r in enumerate(counts + reports, 1)] if reports else []


def choke_prompt(points, evidence):
    data = {key: {"prior": {k: point.get(k) for k in ("ladder", "status", "figure")},
                  "reports": [{k: r.get(k) for k in ("id", "publisher", "publishedAt", "grade", "label", "title", "note")}
                              for r in evidence[key]]} for key, point in points.items()}
    return """Review each shipping chokepoint from the past week's reports, for shipping, energy and insurance desks.
The ladder is Open, Conditional, Restricted, Closed. Move at most one step, and only when the reports you cite show it.
Every number you write must appear in the reports you cite. """ + levels.ESTIMATE_RULE + """
For each chokepoint return:
- ladder: one of Open, Conditional, Restricted, Closed;
- status: one of open, recovering, disrupted, restricted, closed;
- figure: one sentence, at most 200 characters, on where traffic and risk stand now;
- criteria: three to six facts, each at most 220 characters, each with ref (one report id); a fact may name its
  report's date;
- insurance: one sentence on war-risk cover with ref, or omit it if no report covers insurance;
- refs: the report ids you relied on overall.
Return exactly {"chokepoints":{"hormuz":{"ladder":"Restricted","status":"restricted","figure":"...",
"criteria":[{"t":"...","ref":1}],"insurance":{"t":"...","ref":2},"refs":[1,2]}}}
Chokepoints and evidence: """ + json.dumps(data, ensure_ascii=False)


def dated(rows):
    """The cited rows with their publication day added to the text, so a fact may give the date of its report."""
    out = []
    for row in rows:
        stamp = parse_time(row.get("publishedAt"))
        day = f" {stamp.day} {stamp:%b %Y} {stamp:%Y-%m-%d}" if stamp else ""
        out.append(dict(row, note=(row.get("note") or "") + day))
    return out


def update_choke(point, opinion, rows, now):
    """Apply one chokepoint's reply in place. Returns True when its facts were rewritten from cited reports."""
    if not isinstance(opinion, dict):
        return False
    lookup = {r["id"]: r for r in dated(rows)}
    refs = levels.cited(opinion.get("refs"), lookup)
    criteria = []
    for item in opinion.get("criteria") or []:
        row = lookup.get(item.get("ref")) if isinstance(item, dict) and type(item.get("ref")) is int else None
        text = tidy(item.get("t"), 240) if row else ""
        if text and levels.grounded(text, [row]):
            criteria.append({"t": text, "url": row["url"]})
    figure = tidy(opinion.get("figure"), 220)
    # The text and the status change together or not at all, and only on reports that pass the evidence rule.
    if not (levels.evidence_ok(refs) and len(criteria) >= 2 and figure and levels.grounded(figure, refs)):
        return False
    point.update(figure=figure, criteria=criteria[:6])
    ladder, prior = opinion.get("ladder"), point.get("ladder")
    if ladder in LADDER and prior in LADDER and abs(LADDER.index(ladder) - LADDER.index(prior)) == 1:
        point["ladder"], point["since"] = ladder, iso(now)[:10]
        point["history"] = [*(point.get("history") or [])[-29:],
                            {"d": iso(now)[:10], "level": ladder, "why": figure,
                             "url": next(r["url"] for r in refs if not levels.is_estimate(r))}]
    if opinion.get("status") in CHOKE_STATUS:
        point["status"] = opinion["status"]
    cover = opinion.get("insurance") if isinstance(opinion.get("insurance"), dict) else {}
    row = lookup.get(cover.get("ref")) if type(cover.get("ref")) is int else None
    text = tidy(cover.get("t"), 240) if row else ""
    if text and levels.grounded(text, [row]):
        point["insurance"] = {"t": text, "url": row["url"], "stale": False}
    elif isinstance(point.get("insurance"), dict):
        point["insurance"]["stale"] = True
    point.pop("evidenceWithdrawn", None)
    point["assessedAt"] = iso(now)
    return True


def chokepoints(snapshot, buckets, models, now):
    """Review the chokepoint notes with Gemini. Returns a new snapshot; unreviewed chokepoints keep their notes."""
    out = deepcopy(snapshot)
    points = {k: v for k, v in (out.get("chokepoints") or {}).items() if k in CHOKE_THEATRES and isinstance(v, dict)}
    evidence = {k: choke_evidence(buckets, k) for k in points}
    points = {k: v for k, v in points.items() if evidence[k]}
    if not points:
        raise DraftError("No chokepoint evidence")
    text, model = models.complete(choke_prompt(points, evidence), max_tokens=10000, task="analysis")
    replies = extract_json(text).get("chokepoints") or {}
    done = sum(update_choke(point, replies.get(key), evidence[key], now) for key, point in points.items())
    if not done:
        raise DraftError("No chokepoint passed review")
    out.update(chokepointsAssessedAt=iso(now), chokepointsModel=model)
    return out


def scenario_text_prompt(scen, rows, sets=None):
    cases = [{"id": c["id"], "name": c.get("name"), "threshold": c.get("threshold"), "prob": c.get("prob"),
              "priorNarrative": c.get("narrative"), "priorMarkets": c.get("markets"), "impactKeys": list(c.get("impact") or {})}
             for c in scen["cases"]]
    frame = {"resolution": resolution_rules(scen, sets), "question": scen.get("question"), "horizon": scen.get("horizon"), "cases": cases,
             "assumptions": [{"id": a.get("id"), "text": a.get("text")} for a in scen.get("keyAssumptions") or []],
             "indicators": [{"name": i.get("name"), "threshold": i.get("threshold")} for i in scen.get("indicators") or []],
             "reports": [{k: r[k] for k in ("id", "publisher", "publishedAt", "grade", "title", "note")} for r in rows]}
    return """Rewrite the analysis for this scenario set from the past week's reports, for investors, risk analysts and
shipping or energy desks. Follow the frozen resolution criteria and precedence. If a condition is present, assume
the specified parent outcome throughout. The question, cases, thresholds, assumptions and indicators are fixed; write everything else
fresh in your own words. Every number you write must appear in the reports you cite or in that case's prior text.
Return:
- cases: for each case id: narrative (at most 300 characters, what this case looks like from today), markets (at most
  160 characters), impact (one line of at most 160 characters for each impact key), signposts (three to six things
  to watch, each {"text": at most 180 characters, "status": seen, watch or absent, "direction": supports, weakens or unclear for this case, "ref": one report id});
- assumptions: for each assumption id: status (holding, strained or broken) and note (at most 200 characters) with ref;
- indicators: for each indicator by position (0 first): current (at most 160 characters) and status (seen, watch or
  absent) with ref. Leave out an indicator the reports hold no reading for: never write that they lack one;
- decisions: investors and policy, two or three items each of at most 220 characters;
- keyDates: up to five upcoming dated events from the reports, each {"date": "YYYY-MM-DD", "label": at most 140
  characters, "ref": id};
- confidence: one sentence of at most 180 characters on how far the evidence goes;
- refs: the report ids you relied on.
Return one JSON object with exactly these keys, shaped like {"cases":{"<case id>":{"narrative":"...","markets":"...",
"impact":{"<key>":"..."},"signposts":[{"text":"...","status":"watch","ref":1}]}},"assumptions":{"<assumption id>":
{"status":"holding","note":"...","ref":1}},"indicators":{"0":{"current":"...","status":"seen","ref":1}},
"decisions":{"investors":["..."],"policy":["..."]},"keyDates":[{"date":"2027-01-15","label":"...","ref":1}],
"confidence":"...","refs":[1]}.
""" + LASTING + """Scenario set: """ + json.dumps(frame, ensure_ascii=False)


def keyed(value, names=None):
    """A reply's per-item object as a dict: models sometimes return a list of objects carrying their id (or name)."""
    if isinstance(value, dict):
        out = dict(value)
    elif isinstance(value, list):
        out = {}
        for i, item in enumerate(value):
            if isinstance(item, dict):
                key = item.get("id", item.get("index", item.get("position", i)))
                out[str(key)] = item
    else:
        return {}
    for key, name in (names or {}).items():
        if key not in out and name in out:
            out[key] = out[name]
    return out


def ref_id(value):
    """A cited report id, accepting "12" as well as 12."""
    if type(value) is int:
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def update_scenario_text(scen, reply, rows, now, model):
    """Apply one set's rewrite in place. Returns True when every case got a grounded narrative and signposts.

    Fixed framing (question, cases, thresholds, resolution, assumptions and indicator names) is kept. Everything the
    reply covers is replaced; time-bound lists the reply leaves out are cleared rather than left as older analysis.
    """
    if not isinstance(reply, dict):
        print("::notice::scenario text reply was not a JSON object")
        return False
    lookup = {r["id"]: r for r in dated(rows)}
    refs = levels.cited(reply.get("refs"), lookup)
    if not refs:
        # A reply that cites reports item by item but leaves out the overall list still has its sources.
        found = [ref_id(item.get("ref")) for c in keyed(reply.get("cases")).values() if isinstance(c, dict)
                 for item in c.get("signposts") or [] if isinstance(item, dict)]
        refs = levels.cited(found, lookup)
    if not refs:
        print("::notice::scenario text reply cited no report")
        return False
    cases = keyed(reply.get("cases"), {c["id"]: c.get("name") for c in scen["cases"] if c.get("name")})
    planned = {}
    for case in scen["cases"]:
        new = cases.get(case["id"]) if isinstance(cases.get(case["id"]), dict) else {}
        # A case's own framing (its threshold, probability and price ranges) may be restated.
        prior = {"title": "", "note": " ".join(str(case.get(k) or "") for k in ("narrative", "markets", "threshold"))
                 + f" {case.get('prob')}% " + json.dumps(case.get("impact") or {}, ensure_ascii=False)
                 + " " + json.dumps(scen.get("ranges") or {}, ensure_ascii=False)}
        basis = refs + [prior]
        narrative = tidy(new.get("narrative"), 320)
        posts = []
        for post in new.get("signposts") or []:
            row = lookup.get(ref_id(post.get("ref"))) if isinstance(post, dict) else None
            text = tidy(post.get("text"), 200) if row else ""
            if text and post.get("status") in SIGN_STATUS and levels.grounded(text, [row, prior]):
                posts.append({"text": text, "status": post["status"], "direction": signpost_direction(post),
                              "url": row["url"]})
        if not (narrative and levels.grounded(narrative, basis) and len(posts) >= 2):
            print(f"::notice::{case['id']}: narrative {'ok' if narrative and levels.grounded(narrative, basis) else 'missing or ungrounded'}, "
                  f"{len(posts)} usable signposts of {len(new.get('signposts') or [])}")
            return False
        markets = tidy(new.get("markets"), 180)
        impact = {k: tidy(v, 180) for k, v in (new.get("impact") or {}).items()
                  if k in (case.get("impact") or {}) and isinstance(v, str) and levels.grounded(tidy(v, 180), basis)}
        planned[case["id"]] = dict(narrative=narrative, signposts=posts[:6],
                                   markets=markets if markets and levels.grounded(markets, basis) else None, impact=impact)
    for case in scen["cases"]:
        plan = planned[case["id"]]
        case.update(narrative=plan["narrative"], signposts=plan["signposts"])
        if plan["markets"]:
            case["markets"] = plan["markets"]
        if plan["impact"]:
            case["impact"] = {**case.get("impact", {}), **plan["impact"]}
    notes = keyed(reply.get("assumptions"))
    for a in scen.get("keyAssumptions") or []:
        new = notes.get(str(a.get("id"))) or notes.get(a.get("id"))
        new = new if isinstance(new, dict) else {}
        row = lookup.get(ref_id(new.get("ref")))
        note = tidy(new.get("note"), 220) if row else ""
        if note and levels.grounded(note, [row]) and new.get("status") in ASSUMPTION_STATUS:
            a.update(note=note, status=new["status"], url=row["url"])
        else:
            a.pop("note", None)
    given = keyed(reply.get("indicators"))
    for index, ind in enumerate(scen.get("indicators") or []):
        new = given.get(str(index)) if isinstance(given.get(str(index)), dict) else {}
        row = lookup.get(ref_id(new.get("ref")))
        current = tidy(new.get("current"), 180) if row else ""
        ind.pop("asOf", None)
        if current and not NO_READING.search(current) and levels.grounded(current, [row]) and new.get("status") in INDICATOR_STATUS:
            ind.update(current=current, status=INDICATOR_STATUS[new["status"]], source=row["url"])
        else:
            ind.update(current="Not updated in this review.", status="amber")
            ind.pop("source", None)
    decisions = reply.get("decisions") if isinstance(reply.get("decisions"), dict) else {}
    scen["decisions"] = {k: [t for t in (tidy(x, 240) for x in decisions.get(k) or [] if isinstance(x, str))
                             if t and levels.grounded(t, refs)][:3] for k in ("investors", "policy")}
    dates = []
    for item in reply.get("keyDates") or []:
        row = lookup.get(ref_id(item.get("ref"))) if isinstance(item, dict) else None
        when = parse_time(str(item.get("date") or "") + "T00:00:00Z") if row else None
        label = tidy(item.get("label"), 160) if row else ""
        if when and when >= now - timedelta(days=1) and label and levels.grounded(label, [row]):
            dates.append({"date": iso(when)[:10], "label": label, "url": row["url"]})
    scen["keyDates"] = sorted(dates, key=lambda d: d["date"])[:5]
    confidence = tidy(reply.get("confidence"), 200)
    scen["confidenceWhy"] = confidence if confidence and levels.grounded(confidence, refs) else \
        "Automated review of the past week's reports; see the cited sources."
    if isinstance(scen.get("ranges"), dict) and not any(r.get("rebasedAt") for r in scen["ranges"].get("rows") or []):   # live_readings writes it then
        scen["ranges"]["note"] = "Ranges for the end of the horizon under each case, fixed with the scenario framework."
    scen.update(textAssessedAt=iso(now), textModel=model, textMethod=ANALYSIS_METHOD)
    return True


def text_overtaken(key, scen, campaign):
    """Whether a campaign began after this set's analysis was written."""
    if not campaign or campaign.get("set") != key:
        return False
    written = _parse_ts(scen.get("textAssessedAt"))
    return not written or _parse_ts(campaign["since"]) > written


def scenario_text(rows, buckets, models, now, campaign=None):
    """Rewrite each scenario set's analysis with Gemini. Returns new rows; a set that fails keeps its text."""
    out = deepcopy(rows)
    done = 0
    for key, scen in out:
        if not isinstance(scen, dict) or not scen.get("cases"):
            continue
        fresh = _parse_ts(scen.get("textAssessedAt"))
        tried = _parse_ts(scen.get("textTriedAt"))
        if (fresh and now - fresh < SCENARIO_TEXT_INTERVAL and scen.get("textMethod") == ANALYSIS_METHOD
                and not text_overtaken(key, scen, campaign)) or (tried and now - tried < SCENARIO_TEXT_RETRY):
            continue
        evidence = [dict(r, id=i) for i, r in enumerate(evidence_for(key, buckets), 1)]
        if not evidence:
            continue
        try:
            prompt = scenario_text_prompt(scen, evidence, dict(rows))
        except DraftError as exc:
            print(f"::notice::{key}: {exc}")
            continue
        text, model = models.complete(prompt, max_tokens=16000, task="analysis")
        try:
            passed = update_scenario_text(scen, extract_json(text), evidence, now, model)
        except DraftError as error:
            print(f"::notice::{key}: scenario text reply unreadable ({str(error)[:120]})")
            passed = False
        done += passed
        if not passed:
            # Retried after SCENARIO_TEXT_RETRY (an hour) rather than on every 15-minute cycle.
            scen["textTriedAt"] = iso(now)
            print(f"::warning::{key}: scenario text review rejected; keeping the prior text")
    return out


def scenario_moves(cases, before, after):
    moved, kept = [], []
    for case in cases:
        cid, name = case["id"], case.get("name") or case["id"]
        if after[cid] == before[cid]:
            kept.append(f"{name} unchanged at {after[cid]}")
        else:
            moved.append(f"{name} {before[cid]}\u2192{after[cid]}")
    if not moved:
        return "No change (" + "/".join(str(after[c["id"]]) for c in cases) + ")."
    return "; ".join(moved + kept) + "."


def is_tracker(ref):
    return (ref.get("label") == "estimate" or ref["publisher"] in ("IMF PortWatch", "hormuz.data-tracking.net")
            or urlsplit(ref["url"]).hostname in ("portwatch.imf.org", "hormuz.data-tracking.net"))


SAME_WORDS = 0.6     # of the reviewed headline's content words, for a retitled page that is not a live one
NOBODY = re.compile(r"\b(?:nobody|no ?one|none)\b", re.I)
# Pairs a later headline under the same address must not swap.
DIED = re.compile(r"\b(?:killed|dead|dies|died|slain|assassinat\w*)\b", re.I)
LIVED = re.compile(r"\b(?:surviv\w*|alive|unhurt|unharmed)\b", re.I)
STRUCK = re.compile(r"\b(?:launch\w*|strikes?|struck|attack\w*|bomb\w*|hits?|fires?)\b", re.I)
STOPPED = re.compile(r"\b(?:halt\w*|ends?|ended|stops?|stopped|suspend\w*|paus\w*|cease-?fire|truce)\b", re.I)
_COUNT = r"(\d[\d,]*|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
TOLL = re.compile(rf"\b{_COUNT}\s+(?:[\w-]+\s+){{0,2}}?(?:killed|dead|die[sd]?)\b|\b(?:kill(?:s|ed|ing)?|death toll[^\d]{{0,20}}?)\s+(?:at least\s+|to\s+)?{_COUNT}\b", re.I)
_WORDS = "one two three four five six seven eight nine ten eleven twelve".split()


def toll(title):
    """The largest number of dead a headline gives, or None."""
    found = [(a or b).lower().replace(",", "") for a, b in TOLL.findall(title)]
    return max((_WORDS.index(n) + 1 if n in _WORDS else int(n) for n in found), default=None)


def reversed_by(old, new):
    """Whether the new headline turns the old one round: dead to alive, fighting to halt, or a lower death toll."""
    turned = any(one.search(old) and not one.search(new) and other.search(new) and not other.search(old)
                 for one, other in ((DIED, LIVED), (LIVED, DIED)))
    halted = bool(STOPPED.search(new)) != bool(STOPPED.search(old)) and bool(STRUCK.search(old) and (STRUCK.search(new) or STOPPED.search(new)))
    before, after = toll(old), toll(new)
    return turned or halted or (before is not None and after is not None and after < before)


def in_set(current, key):
    """The current reports, each marked with whether it belongs to the theatres this set reads."""
    if current is None:
        return None
    wanted = set(SET_THEATRES.get(key, DEFAULT_THEATRES))
    return {link: {**row, "inSet": bool(wanted & set(row["theatres"]))} if "theatres" in row else row
            for link, row in current.items()}


def same_news(read, row):
    """Whether a retitled page may stand for the one reviewed: a live page, or a headline that keeps most of its words.
    A correction, retraction or denial never does."""
    old, new = read["title"], row["title"]
    if (CORRECTION.search(new) and not CORRECTION.search(old)
            or any(rx.search(new) and not rx.search(old) for rx in (NEGATED, NOBODY))
            or contradicts(old, new) or reversed_by(old, new)):
        return False
    if LIVE_COVERAGE_PATH.search(urlsplit(read["url"]).path) or any(
            rx.search(text) for rx in (LIVE_TITLE, LIVE_PAGE_TITLE) for text in (old, new)):
        return True
    words = event_tokens(old)
    return bool(words) and len(words & event_tokens(new)) >= SAME_WORDS * len(words)


def scenario_refs(refs, made, pool, current=None):
    """Validate citations at publication. Older reviews omit the tracker label and reporting origin. `current` is
    {link: report}: a live page keeps its link but changes its headline and time, and stands as it was reviewed."""
    if not isinstance(refs, list):
        return None
    checked, seen = [], set()
    for ref in refs:
        if not isinstance(ref, dict) or not all(isinstance(ref.get(k), str) and ref[k].strip()
                                                for k in ("title", "publisher", "publishedAt", "url")):
            return None
        link = moderation_url(ref["url"])
        if not link or not all(isinstance(ref.get(k, ""), str) for k in ("label", "grade", "origin")):
            return None
        if pool is not None:
            found = next((r for r in pool if all(ref[k] == r[k] for k in ("title", "url", "publisher", "publishedAt"))), None)
            if not found and current is not None and not is_tracker(ref):
                row, read = current.get(link), parse_time(ref["publishedAt"])
                if row and all(ref[k] == row[k] for k in ("title", "url", "publisher", "publishedAt")):
                    found = row if row.get("inSet", True) else None   # unchanged, and only cut from the pool by a cap
                elif (row and read and row["publisher"] == ref["publisher"] and parse_time(row["publishedAt"]) >= read
                      and same_news(ref, row)):
                    # Nothing from the later version is borrowed but its grading, which must not have changed.
                    found = {**ref, **{k: row[k] for k in ("grade", "label", "origin")}, "note": ""}
            if not found or any(ref[k] != found.get(k) for k in ("grade", "label", "origin") if k in ref):
                return None
            ref = {k: v for k, v in found.items() if k not in ("theatres", "inSet")}
        when = parse_time(ref["publishedAt"])
        tracker = is_tracker(ref)
        if not when or when > made or made - when > (timedelta(days=14) if tracker else levels.EVIDENCE_WINDOW):
            return None
        # A tracker can publish several distinct readings on a common page.
        if link in seen and not tracker:
            return None
        seen.add(link)
        checked.append({**ref, "note": ref.get("note", "") if pool is not None else "",
                        "origin": ref.get("origin") or ref["publisher"].split(" (via ", 1)[0],
                        "label": "estimate" if tracker else ref.get("label", "")})
    return checked


def lost_citation(result, made, pool, current=None):
    """Why a set's citations fail, naming the first report at fault."""
    cases = result.get("cases")
    for case in (cases.values() if isinstance(cases, dict) else []):
        refs = case.get("refs", []) if isinstance(case, dict) else []
        for ref in refs if isinstance(refs, list) else []:
            if scenario_refs([ref], made, pool, current) is None:
                name = tidy(f"{ref.get('publisher')}, {ref.get('title')}", 200) if isinstance(ref, dict) else "unreadable"
                if scenario_refs([ref], made, None) is None:
                    return "a citation fails its checks: " + name
                row = (current or {}).get(moderation_url(ref["url"]))
                if not row:
                    return "a cited report is no longer in the feed: " + name
                if any(ref.get(k, row.get(k)) != row.get(k) for k in ("title", "publisher", "publishedAt", "grade", "label", "origin")):
                    return "a cited page was retitled or regraded since the review: " + name
                return "a cited report is not among this set's reports: " + name
    return "the odds, notes or evidence break the rules"


def valid_scenario_changes(before, result, made, pool, current=None, step=MAX_STEP):
    """Recheck the review's probability and evidence rules before mutating the published set."""
    after, notes = result["proposed"], result.get("cases")
    if (result.get("reasons") or result.get("published") != before or set(after) != set(before)
            or not isinstance(notes, dict) or not set(notes).issubset(before) or not before
            or any(type(p) is not int or not 0 <= p <= 100 for p in [*before.values(), *after.values()])
            or any(type(p) is not int for p in result["published"].values())
            or sum(after.values()) != 100):
        return False
    for cid, old in before.items():
        case = notes.get(cid, {})
        if not isinstance(case, dict) or not isinstance(case.get("note", ""), str):
            return False
        if "prob" in case and (type(case["prob"]) is not int or case["prob"] != after[cid]):
            return False
        delta = abs(after[cid] - old)
        refs = scenario_refs(case.get("refs", []), made, pool, current)
        if refs is None or not large_move_ok(delta, refs, step) or (case.get("note") and (not refs or not levels.grounded(case["note"], refs))):
            return False
        if delta >= MATERIAL and not levels.evidence_ok(refs):
            return False
        if delta and not any(not levels.is_estimate(r) for r in refs):
            return False
    return True


def scenarios(rows, review, now, buckets=None, current=None, campaign=None):
    """Publish the automated scenario review (data/scenario-shadow.json) onto the scenario sets.

    Pure: returns a new list of [id, set] rows. A set is updated only when the review is fresh, passed its
    rules and was made against the figures published now; any other set keeps its prior release.
    """
    made = parse_time(review.get("generatedAt")) if isinstance(review, dict) else None
    if (not made or type(review.get("method")) is not int or review.get("method") != 1
            or not timedelta(0) <= now - made <= SCENARIO_REVIEW_AGE):
        raise DraftError("No fresh scenario review")
    out, done, day = deepcopy(rows), 0, iso(now)[:10]
    results = review.get("sets") if isinstance(review.get("sets"), dict) else {}
    for row in out:
        key, scen = row[0], row[1]
        result = results.get(key)
        if not (isinstance(scen, dict) and isinstance(result, dict) and isinstance(result.get("proposed"), dict)):
            continue
        cases = scen.get("cases") or []
        before = {c["id"]: c.get("prob") for c in cases}
        after = result["proposed"]
        pool = evidence_for(key, buckets) if buckets is not None else None
        mine = in_set(current, key)
        assessed = parse_time(scen.get("assessedAt"))
        if assessed and made <= assessed:
            continue
        # The wider step is read from escalation.json, never from the review.
        # It is allowed once per campaign: a review published under it is recorded on the set.
        under = campaign["since"] if campaign and campaign.get("set") == key else None
        step = ESCALATION_STEP if under and scen.get("campaignReview") != under else MAX_STEP
        if len(cases) != len(before) or not valid_scenario_changes(before, result, made, pool, mine, step):
            why = ("it was made against other published odds" if result.get("published") != before
                   else lost_citation(result, made, pool, mine))
            print(f"::warning::{key}: scenario review not published, {why}")
            continue
        notes = result.get("cases") or {}
        try:
            rules = resolution_rules(scen, dict(rows))
        except DraftError as error:
            print(f"::warning::{key}: scenario review not published, {error}")
            continue
        if scen.get("resolution"):
            # Older unbound reviews must not change a dated contract, even with matching prior odds.
            if result.get("rules") != rules or day >= (rules.get("date") or "") or scen["resolution"].get("outcome"):
                print(f"::warning::{key}: scenario review not published, its resolution rules do not match or the question has closed")
                continue
            if "condition" in rules:
                scen["resolution"]["condition"] = rules["condition"]
        # A second review on one day is measured from where the day began, so it cannot erase the day's move.
        earlier = next((c for c in scen.get("changes") or [] if c.get("d") == day), None)
        past = [h for h in scen.get("history") or [] if str(h.get("d")) < day]
        start = before
        if (earlier or any(h.get("d") == day for h in scen.get("history") or [])) and past and set(past[-1].get("p") or {}) == set(before):
            start = past[-1]["p"]
        for case in cases:
            new, old = after[case["id"]], start[case["id"]]
            case["trend"] = "up" if new > old else "down" if new < old else "flat"
            case["prob"] = new
            note = (notes.get(case["id"]) or {}).get("note")
            if note:
                case["lastNote"] = note
            else:
                case.pop("lastNote", None)
        posts = result.get("signposts")
        posts = [post for post in posts if isinstance(post, dict)] if isinstance(posts, list) else []
        positions = [(post.get("case"), post.get("n")) for post in posts if type(post.get("n")) is int]
        for post in posts:
            if (post.get("proposed") not in SIGN_STATUS or post.get("direction") not in ("supports", "weakens", "unclear")
                    or positions.count((post.get("case"), post.get("n"))) != 1):
                continue
            case = next((c for c in cases if c["id"] == post.get("case")), None)
            signs = (case or {}).get("signposts") or []
            if not isinstance(signs, list) or type(post.get("n")) is not int or not 1 <= post["n"] <= len(signs):
                continue
            sign = signs[post["n"]-1]
            if not isinstance(sign, dict) or not sign.get("text") or sign.get("status") not in SIGN_STATUS:
                continue
            if post.get("text") != tidy(sign.get("text"), 240) or post.get("published") != sign.get("status"):
                continue  # A narrative refresh replaced this sign or a newer review changed it.
            # A legacy review cannot overwrite a direction it never recorded.
            if post.get("priorDirection", "unclear") != signpost_direction(sign):
                continue
            if post["proposed"] == sign["status"] and post["direction"] == signpost_direction(sign):
                continue
            if "statusEvidence" in sign and not isinstance(sign["statusEvidence"], dict):
                continue
            last = parse_time((sign.get("statusEvidence") or {}).get("reviewedAt"))
            if last and last >= made:
                continue
            refs = scenario_refs(post.get("refs"), made, pool, mine)
            if not refs or len(refs) > 3 or not levels.evidence_ok(refs):
                continue
            # The sign's original link supports its wording. A later assessment can cite other reports.
            sign["status"] = post["proposed"]
            sign["direction"] = signpost_direction(post)
            sign["statusEvidence"] = {"reviewedAt": iso(made), "refs": [
                {k: ref[k] for k in ("title", "publisher", "url", "publishedAt", "grade") if k in ref}
                for ref in refs[:3]]}
        order = sorted(cases, key=lambda c: (after[c["id"]] == start[c["id"]], -abs(after[c["id"]]-start[c["id"]])))
        reasons = [notes[c["id"]]["note"] for c in order if (notes.get(c["id"]) or {}).get("note")][:2]
        refs = [r["url"] for c in order for r in (notes.get(c["id"]) or {}).get("refs") or []]
        told = {m.get("id"): m for m in (earlier or {}).get("moves") or []}
        moves = [{"id": cid, "before": start[cid], "after": after[cid],
                  "note": (notes.get(cid) or {}).get("note") or (told.get(cid) or {}).get("note") or "",
                  "src": list(dict.fromkeys([r["url"] for r in (notes.get(cid) or {}).get("refs") or []]
                                            or (told.get(cid) or {}).get("src") or []))}
                 for cid in start if start[cid] != after[cid]]
        text = " ".join([scenario_moves(cases, start, after), *reasons])
        src = list(dict.fromkeys(refs))
        if earlier and after == before:      # nothing moved this time: the day's reasons and sources stand
            entry = earlier
        else:
            if earlier and earlier.get("moves") and not moves:
                text = " ".join([f"Back where the day began ({'/'.join(str(after[c['id']]) for c in cases)}): "
                                 "the earlier move today is reversed.", *reasons])
            entry = {"d": day, "text": text, "src": src, "moves": moves}
        scen["changes"] = [*[c for c in scen.get("changes") or [] if c.get("d") != day][-59:], entry]
        if under and result.get("campaign") == under:
            scen["campaignReview"] = under
        scen["history"] = [*[h for h in scen.get("history") or [] if h.get("d") != day][-119:],
                           {"d": day, "p": dict(after)}]
        state = result.get("state") if isinstance(result.get("state"), dict) else {}
        state_refs = scenario_refs(state.get("refs"), made, pool, mine)
        if (isinstance(state.get("text"), str) and state["text"] and state_refs and len(state_refs) <= 3
                and levels.evidence_ok(state_refs) and levels.grounded(state["text"], state_refs)):
            scen["currentState"] = state["text"]
            scen["stateRefs"] = [review_ref(ref) for ref in state_refs]
        rest = [part for part in re.split(r"(?<=\.)\s+", scen.get("method") or "")
                if part and "Claude" not in part and not part.startswith("Automated daily review")]
        method = SCENARIO_METHOD
        if step != MAX_STEP:
            method = method.replace("in a review,", f"in a review ({step} during a large-scale campaign, on three strong sources),")
        scen["method"] = " ".join([method, *rest])
        scen.update(asOf=f"{now.day} {now:%b %Y}", assessedAt=iso(now),
                    review={"by": str(review.get("model") or "AI model"), "date": day,
                            "status": "Automated, no human review"})
        done += 1
    if not done:
        raise DraftError("No scenario set passed review")
    return out


# The levels are the site's headline judgment, so they ask the strongest model first and fall back in order.
LEVEL_MODELS = ("gemini-helium", "gemini-pro-latest", "gemini-flash-latest", "gemini-3.5-flash-lite")


class strongest:
    """Use the level models for one review, then restore the run's own order."""
    def __init__(self, models):
        self.models = models

    def __enter__(self):
        self.held = getattr(self.models, "gemini_models", None)
        self.models.gemini_models = list(LEVEL_MODELS)
        return self.models

    def __exit__(self, *_):
        self.models.gemini_models = self.held


def level_interval(snap, store=None, campaign=None):
    """Four hours, or one when only a light model was free last time or the news has reversed a published line."""
    # A line the last review could not renew, for want of reports, would not be renewed by another one either.
    overtaken = any(facts.reversed_since(store or {}, f"theatre:{key}", row["assessedAt"])
                    for key, row in (snap.get("theatres") or {}).items()
                    if isinstance(row, dict) and row.get("assessedAt") and row["assessedAt"] == snap.get("levelsAssessedAt"))
    return timedelta(hours=1 if overtaken or "lite" in str(snap.get("levelsModel")) else 2 if campaign else 4)


def settle_strait(doc, data, now):
    """Keep the countries in step with Hormuz between reviews, and the Gulf states theatre no lower than its highest one."""
    snap = levels.snapshot_of(doc)
    states = snap.get("states") or {}
    before = deepcopy(states)
    # Ratings made on an older scale never looked off the coast, so their words must not say so.
    if not states or snap.get("levelsMethod", levels.METHOD) != levels.METHOD or not levels.with_strait(states, snap, now, before):
        return
    gulf = (snap.get("theatres") or {}).get("gulf") or {}
    tops = {k: states[k]["level"] for k in levels.MEMBERS["gulf"] if k in states
            and (at := _parse_ts(states[k].get("assessedAt"))) and now - at < timedelta(days=3)}
    top, was = max(tops.values(), default=0), gulf.get("level")
    own = gulf.get("own") or was
    if was and tops and (top > own or "own" in gulf):   # `own` is its last reviewed level, kept while the strait lifts it
        drivers = [k for k, n in tops.items() if n == top] if top >= own else []
        gulf.update(level=max(top, own), drivers=drivers, refs=[], own=own,
                    line=states[drivers[0]]["line"] if drivers else f"Level {own} at its last review. Hormuz no longer sets a higher minimum.",
                    reasons=[f"highest of its countries: {', '.join(drivers)}"] if drivers else [f"criterion {own} met"])
        # The day this rule first applies is not a day the risk rose.
        if gulf["level"] != was and all("own" in before[k] for k in drivers):
            gulf.update(prev=was, changedAt=iso(now), trend="up" if gulf["level"] > was else "down")
    write_json(data / "desk.json", doc, separators=(",", ":"), newline=False)


def settle_escalation(doc, data, campaign, now):
    """Hold an active campaign's levels on every refresh, with or without a model, and release them when it is over."""
    snap = levels.snapshot_of(doc)
    if snap.get("levelsMethod", levels.METHOD) != levels.METHOD:
        return
    if escalation.escalate(snap, campaign, now) if campaign else escalation.release(snap, now):
        record_level_history(doc, path=data / "level-history.json", now=now)
        write_json(data / "desk.json", doc, separators=(",", ":"), newline=False)


def refresh(data, models, now, holds):
    def read(name):
        return json.loads((data / (name + ".json")).read_text())

    doc, feed = retire(read("desk")), read("feed")
    # Never let a model carry withdrawn prose forward as prior analysis.
    if apply_profile_holds(doc, holds):
        write_json(data / "desk.json", doc, separators=(",", ":"), newline=False)
    checked = parse_time(feed.get("lastSuccessfulCheck"))
    if feed.get("curatedOnly") or not checked or not now-timedelta(minutes=90) <= checked <= now:
        raise DraftError("Held or stale evidence. Keeping prior release.")
    archive = read("wire-archive")
    direct = finance.reports(finance.read(data / finance.PATH.name), now, holds)
    country_feed = dict(feed, items=[*direct, *feed.get("items", [])])
    # Trackers' figures for the reviews that judge the present: levels, chokepoints and (in scenario_shadow) the odds. The texts
    # that stay up for days do without them.
    shipping = read("portwatch") if (data / "portwatch.json").exists() else {}
    snap = levels.snapshot_of(doc)
    campaign = escalation.current(data, now)
    store = facts.load(data, now)
    models.background = facts.block(store)
    score = dict(doc["cols"]["scorecards"])["latest"]
    scen_rows = doc["cols"].get("scenarios") or []
    prof_rows = doc["cols"].get("profiles") or []
    ctx_rows = doc["cols"].get("context") or []
    ctx_doc = dict(ctx_rows).get("theatres") if all(isinstance(r, list) and len(r) == 2 for r in ctx_rows) else None
    # Each theatre has its own clock. A Gemini review's own stamp counts, so text without one is reviewed straight away.
    ctx_due = context_due((ctx_doc or {}).get("theatres") or {}, now)
    ctx_stamp = None if ctx_due else iso(now)
    prof_stamp = None if any(isinstance(p, dict) and profile_due(p, now) for _, p in prof_rows) else iso(now)
    scen_stamps = [_parse_ts(s.get("assessedAt") or s.get("asOf")) for _, s in scen_rows if isinstance(s, dict)]
    scen_stamp = iso(min(scen_stamps)) if scen_stamps and None not in scen_stamps else None
    # A set still showing the pre-Gemini "where we are now" line is refreshed as soon as a review supplies one.
    shadow_path = data / "scenario-shadow.json"
    shadow = json.loads(shadow_path.read_text()) if shadow_path.exists() else {}
    if mentions_held(shadow, holds):   # held since the review was written
        shadow = {}
    # Due when any set's analysis is two days old, except a set that failed within the last six hours.
    text_due = [b for k, b in scen_rows if isinstance(b, dict)
                and not (b.get("textMethod") == ANALYSIS_METHOD and _parse_ts(b.get("textAssessedAt")) and now - _parse_ts(b["textAssessedAt"]) < SCENARIO_TEXT_INTERVAL
                         and not text_overtaken(k, b, campaign))
                and not (_parse_ts(b.get("textTriedAt")) and now - _parse_ts(b["textTriedAt"]) < SCENARIO_TEXT_RETRY)]
    text_stamp = None if text_due else iso(now)
    if any(isinstance(body, dict) and "stateRefs" not in body and ((shadow.get("sets") or {}).get(key) or {}).get("state")
           for key, body in scen_rows):
        scen_stamp = None
    # Each review is done again once when ANALYSIS_METHOD goes up. The scenario odds come from another job, so they wait for a
    # review made after the odds now shown.
    methods = doc.get("reviewMethods") if isinstance(doc.get("reviewMethods"), dict) else {}
    made = _parse_ts(shadow.get("generatedAt"))
    if methods.get("scenarios") != ANALYSIS_METHOD and made and scen_stamp and made > max(scen_stamps):
        scen_stamp = None
    # A campaign does not wait for the daily clock: a review made after the odds shown for its set publishes at once.
    shown = dict(scen_rows).get(campaign["set"]) if campaign else None
    if made and isinstance(shown, dict) and (at := _parse_ts(shown.get("assessedAt"))) and made > at:
        scen_stamp = None
    failed, model_runs, broken = [], 0, False   # broken: something other than an account failed
    waiting = {kind: at for kind, at in (doc.get("failedReviews") if isinstance(doc.get("failedReviews"), dict) else {}).items()
               if _parse_ts(at) and now - FAILED_RETRY < _parse_ts(at) <= now}
    # Finished parts of a review that ran out of time. A report withheld since then may be in them, so they are dropped.
    drafts = doc.get("reviewDrafts") if isinstance(doc.get("reviewDrafts"), dict) else {}
    if mentions_held(drafts, holds):
        drafts = {}
        doc.pop("reviewDrafts", None)
        write_json(data / "desk.json", doc, separators=(",", ":"), newline=False)

    def set_aside(kind, kept=None):
        """Let the other reviews run for the next hour, and save what this one finished."""
        failed.append(kind)
        waiting[kind] = iso(now)
        doc["failedReviews"] = waiting
        if kept and kind == "profiles":
            doc["cols"]["profiles"] = kept
        elif kept:
            drafts[kind] = kept
            doc["reviewDrafts"] = drafts
        write_json(data / "desk.json", doc, separators=(",", ":"), newline=False)

    for kind, baseline, stamp, interval in (
        ("regional", snap, (snap.get("levelsAssessedAt") or snap.get("updated"))
         if snap.get("levelsMethod") == levels.METHOD else None, level_interval(snap, store, campaign)),
        ("countries", score, score.get("asOf"), timedelta(days=5)),
        ("scenarios", None, scen_stamp, SCENARIO_INTERVAL),
        ("profiles", None, prof_stamp, PROFILE_INTERVAL),
        ("context", None, ctx_stamp, CONTEXT_INTERVAL),
        ("chokepoints", snap, snap.get("chokepointsAssessedAt"), CHOKE_INTERVAL),
        ("scenario_text", None, text_stamp, SCENARIO_TEXT_INTERVAL),
    ):
        previous = _parse_ts(stamp)
        if kind in ("regional", "countries", "context", "chokepoints") and methods.get(kind) != ANALYSIS_METHOD:
            previous = None
        if kind == "regional" and snap.get("levelsAssessedAt") and "states" not in snap:   # the first review with country levels
            previous = None
        if kind == "regional" and campaign and previous and _parse_ts(campaign["since"]) > previous:
            previous = None
        if previous and now-interval < previous <= now or (kind == "scenarios" and not scen_rows) \
                or (kind == "profiles" and (not prof_rows or model_runs)) \
                or (kind == "context" and (not ctx_doc or model_runs)) \
                or (kind == "chokepoints" and (not snap.get("chokepoints") or model_runs)) \
                or (kind == "scenario_text" and (not scen_rows or model_runs)):
            # Profiles wait for a run with no other model review, so one step stays inside its time limit.
            continue
        if kind in waiting:
            print(f"{kind} review waits: the last try, at {waiting[kind]}, failed")
            continue
        try:
            model_runs += kind in ("regional", "countries", "profiles", "context", "chokepoints")
            if kind == "regional":
                evidence = levels.gather_evidence(feed, archive, read("situation"), holds, now, shipping, True)
                for key, rows in evidence.items():
                    evidence[key] = [r for r in rows if not sports_feature(r["title"])]
                with strongest(models):
                    new = regional(snap, evidence, models, now, store, campaign)
                if campaign:   # before the level history is written, so a held level is not logged as a fall and a rise
                    escalation.escalate(new, campaign, now, snap)
            elif kind == "countries":
                selection = {}
                reports = country_reports(country_feed, archive, now, holds, selection, assessed_at=score.get("asOf"))
                new = countries(score, reports, models, now, drafts.get(kind), selection)
            elif kind == "profiles":
                new = profiles(prof_rows, country_reports(country_feed, archive, now, holds), models, now)
            elif kind == "scenario_text":
                buckets = levels.gather_evidence(feed, archive, read("situation"), holds, now)
                new = scenario_text(doc["cols"].get("scenarios") or [], {k: [r for r in v if not sports_feature(r["title"])]
                                                for k, v in buckets.items()}, models, now, campaign)
            elif kind == "chokepoints":
                buckets = levels.gather_evidence(feed, archive, read("situation"), holds, now, shipping)
                new = chokepoints(snap, {k: [r for r in rows if not sports_feature(r["title"])]
                                         for k, rows in buckets.items()}, models, now)
            elif kind == "context":
                evidence = levels.gather_evidence(feed, archive, read("situation"), holds, now)
                new = context(ctx_doc, {k: [r for r in rows if not sports_feature(r["title"])]
                                        for k, rows in evidence.items()}, models, now, drafts.get(kind),
                              ctx_due if methods.get(kind) == ANALYSIS_METHOD else None)
            else:
                buckets = levels.gather_evidence(feed, archive, read("situation"), holds, made, shipping) if made else {}
                current = levels.current_reports(feed, archive, read("situation"), holds, now) if made else {}
                new = scenarios(doc["cols"].get("scenarios") or [], shadow, now, buckets, current, campaign)
        except DraftError as error:
            if kind == "scenarios":
                # The review runs every six hours; until a usable one exists the prior odds stand.
                print(f"::notice::Scenario odds kept: {error}.")
                continue
            set_aside(kind, getattr(error, "kept", None))
            broken |= not isinstance(error, NoReply)
            if isinstance(error, NoReply) and not getattr(models, "answered", 1):
                print("::warning::No model answered in this run. Every review waits an hour.")
                waiting.update(dict.fromkeys(MODEL_REVIEWS, iso(now)))
                write_json(data / "desk.json", doc, separators=(",", ":"), newline=False)
            print(f"::warning::{kind} review rejected ({type(error).__name__}: {str(error)[:160]}). Keeping prior release.")
            continue
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            set_aside(kind)
            broken = True
            print(f"::warning::{kind} review rejected ({type(error).__name__}). Keeping prior release.")
            continue
        prior = deepcopy(doc)
        if drafts.pop(kind, None):
            doc["reviewDrafts"] = drafts
        if not doc.get("reviewDrafts"):
            doc.pop("reviewDrafts", None)
        methods[kind] = ANALYSIS_METHOD
        doc["reviewMethods"] = methods
        if kind in ("scenarios", "profiles", "context", "scenario_text"):
            doc["cols"]["scenarios" if kind == "scenario_text" else kind] = [["theatres", new]] if kind == "context" else new
            write_json(data / "desk.json", doc, separators=(",", ":"), newline=False)
            print(f"Published {kind} review at {iso(now)}")
            continue
        if kind == "countries":
            baseline.pop("confidence", None)
        baseline.update(new)
        if kind == "regional":
            if levels.snapshot_of(prior).get("levelsMethod") == levels.METHOD:
                stamp_level_changes(prior, doc)
            record_level_history(doc, path=data / "level-history.json", now=now)
        write_json(data / "desk.json", doc, separators=(",", ":"), newline=False)
        print(f"Published {kind} review at {iso(now)}")
    settle_escalation(doc, data, campaign, now)
    settle_strait(doc, data, now)
    if failed and models.limited:   # a pause until midnight UTC, not a failure
        print("Reviews wait: the daily AI limit is reached: " + ", ".join(failed))
    elif failed and not broken and models.no_account():
        print("::warning::Reviews wait: every AI account refused this run: " + ", ".join(failed))
    elif failed:
        raise DraftError("Review failed: " + ", ".join(failed))


if __name__ == "__main__":
    refresh(DATA, Models(), now_utc(), held_news_urls())
