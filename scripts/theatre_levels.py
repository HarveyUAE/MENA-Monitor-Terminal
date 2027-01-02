#!/usr/bin/env python3
"""Shadow theatre-level check: a model proposes a level and code applies the published rules.

Nothing here changes the published levels. The result goes to data/theatre-levels.json so the two
can be compared on the Methodology page before any switch is made.

Rules enforced in code (the same ones the Methodology page states):
  - highest criterion met;
  - evidence: one source graded B3 or better, or two independent sources; partisan or state media
    alone cannot raise a level;
  - chokepoint floor: Conditional 3, Restricted 4, Closed 5;
  - breadth: level 4 needs reports from two days, level 5 from three, each with two independent sources or one
    official record; a claim that falls short is lowered to the level its reports support;
  - a level comes down only after its criterion has not been met for 5 days.
"""
import argparse
import json
import re
import sys
from datetime import timedelta
from pathlib import Path

from ai_drafts import (DraftError, Models, extract_json, iso, load_json, now_utc, loose_figures, parse_time,
                       tidy, write_json)
from digest_quality import independent_sources, secondary_report
from refresh_portwatch import estimates
from theatre_merge import canon
from fetch_feeds import (contested_urls, SHIP_HIT_AT_SEA, THEATRES, UKMTO_NOTICE, classify_theatre, event_tokens, held_news_urls, mentions_held, moderation_url,
                         news_url_allowed, off_theatre, severity_of, sports_feature, theatre_matched)

ROOT = Path(__file__).resolve().parents[1]
THEATRE_IDS = tuple(sorted(key for key, _ in THEATRES))
# Must match LVDEF[1..5] in index.html (a test checks this).
CRITERIA = (
    "No material incidents. Shocks are absorbed without policy change.",
    "Rising tension, hostile rhetoric or isolated incidents. Trade, energy and markets are not affected.",
    "Repeated incidents or a live political, security or economic crisis inside the theatre. Policy is reacting, but trade, energy and capital flows still work.",
    "Sustained armed violence or repeated strikes inside the theatre, or a blockade, closure or sanctions still in force that are disrupting its own trade, energy flows or payments.",
    "War on the theatre's own territory or waters: fighting or strikes on most days of the past week that kill people or stop trade on a large scale, or a large-scale air or missile campaign against it under way now. One strike, a price rise or a war next door does not count.",
)
# What counts as inside each theatre. An event elsewhere, however serious, is not evidence for it.
SCOPE = {
    "hormuz": "the Strait of Hormuz, its approaches and the Gulf of Oman shipping lanes",
    "iran": "Iranian territory, waters and airspace, Iran's nuclear file and the blockade of its ports",
    "gulf": "the territory and economies of Saudi Arabia, the UAE, Qatar, Kuwait, Bahrain and Oman, and OPEC+ policy. "
            "Attacks on ships at sea belong to hormuz or redsea unless a Gulf state's port, terminal or land was hit",
    "redsea": "Yemen, the Red Sea, Bab el-Mandeb, the Gulf of Aden and Houthi exchanges with Saudi Arabia",
    "levant": "Israel, Gaza, the West Bank and Jordan, and Eastern Mediterranean gas",
    "lebanon": "Lebanon and Syria, including the Golan",
    "iraq": "Iraqi territory, its oil terminals and the waters off Basra",
    "sudan": "Sudan and South Sudan",
    "turkey": "Turkey's politics, economy and forces",
    "libya": "Libya, Tunisia, Algeria, Morocco and Western Sahara",
    "nile": "Egypt, Ethiopia, Eritrea and Somalia. The Sudan war belongs to sudan",
}
# The countries the map rates one by one, on the same criteria. Iran and Iraq are theatres of their own, so their level is
# the theatre's. A theatre made of several countries takes the highest level among them (see roll_up).
STATES = {
    "SA": ("Saudi Arabia", r"\b(?:Saudis?|Riyadh|Jeddah|Yanbu|Dammam|Jubail|Jazan|Jizan|Najran|Abha|Khamis Mushait|Abqaiq|Ras Tanura|Aramco)\b"),
    "AE": ("the United Arab Emirates", r"\b(?:UAE|U\.A\.E|United Arab Emirates|Emiratis?|Dubai|Abu Dhabi|Fujairah|Khor Fakkan|Sharjah|Al Dhafra)\b"),
    "QA": ("Qatar", r"\b(?:Qataris?|Qatar|Doha|Ras Laffan|Al[- ]Udeid)\b"),
    "KW": ("Kuwait", r"\b(?:Kuwaitis?|Kuwait|Mina (?:al-|Al )?Ahmadi)\b"),
    "BH": ("Bahrain", r"\b(?:Bahrainis?|Bahrain|Manama)\b"),
    "OM": ("Oman", r"(?:(?<!Gulf of )\b(?:Omanis?|Oman)\b(?! Sea)|\b(?:Muscat|Khasab|Sohar|Duqm|Salalah)\b)"),
    "YE": ("Yemen", r"\b(?:Yemenis?|Yemen|Sana'?a|Taiz|(?<!Gulf of )Aden|Hodeidah?|Hudaydah|Saada|Ras Isa|Marib|Mocha)\b"),
}
STATE_IDS = tuple(STATES)
# A ship attacked this close to a country's coast counts for that country. UKMTO measures from a town on the shore.
COAST_NM = 24
STATE_SCOPE = {key: f"{name}'s own land, airspace, ports and terminals, and the sea within {COAST_NM} nautical miles of its coast, so a ship "
                    f"attacked there counts. Not attacks that {name} carries out elsewhere, and not its ships hit anywhere else"
               for key, (name, _) in STATES.items()}
MEMBERS = {"gulf": ("SA", "AE", "QA", "KW", "BH", "OM"), "redsea": ("YE",)}
# Iran's ports lie behind the strait and under the same blockade, so its status is a minimum for Iran as well.
CHOKE = {"hormuz": ("hormuz",), "iran": ("hormuz",), "redsea": ("babelmandeb", "suez")}
LADDER_FLOOR = {"Open": 0, "Conditional": 3, "Restricted": 4, "Closed": 5}
HOLD = timedelta(days=5)
EVIDENCE_WINDOW = timedelta(days=7)
PER_THEATRE = 24
# The gravest reports fill this many places and the newest take the rest. A level read only from the worst of the week
# misses the truce or the halt that followed it, and then contradicts the brief, which reads the latest first.
GRAVEST = 16
GRAVEST_PER_DAY = 3
PER_STORY = 2
MIN_INTERVAL = timedelta(hours=17)   # once a day; the later scheduled runs are second chances
HISTORY_LIMIT = 300
BATCH = 8  # theatres per model call, to keep each reply within the time limit
MODEL_TIMEOUT = 200
# Bump when the way levels are derived changes, so earlier state is not carried into the new comparison.
METHOD = 6
HISTORY_WINDOW = timedelta(days=120)
# A tracker's count of ships ("estimate", from refresh_portwatch.estimates) tells a review how large the disruption is. It
# is not a report of an event, so it never meets the evidence rule, adds a day or renews a level.
WEAK_LABELS = {"partisan", "state", "social", "osint", "estimate", "analysis"}
ESTIMATE_RULE = ('Rows labelled "estimate" are trackers\' counts of ships and cargo. Use them to judge the scale of disruption to shipping, '
                 "and give such a figure only as an estimate, with its limits. They cannot support a change on their own, and must "
                 "never be compared with a figure or threshold from another source.")
CHANNELS = {"energy", "shipping", "trade", "capital", "security"}
GRADE_RANK = {"A": 0, "B": 1, "C": 2}


def is_weak(row):
    src = str(row.get("publisher") or row.get("source") or "")
    return secondary_report(row) or src.removesuffix(" (via Google News)") == "The Spectator Index" or row.get("label") in WEAK_LABELS or (
        row.get("label") == "aggregator" and not src.endswith(" (via Google News)")
    )


def is_estimate(row):
    return row.get("label") == "estimate"


def strong(row):
    return bool(re.match(r"^[AB][1-3]$", row.get("grade") or "")) and not is_weak(row)


def evidence_ok(rows):
    if any(strong(row) for row in rows):
        return True
    candidates = [{"source": row["origin"], "title": row.get("title") or "", "summary": row.get("note")}
                  for row in rows if not is_weak(row)]
    return len({name.casefold() for name in independent_sources(candidates)}) >= 2


def supported(claim, rows):
    """The highest level up to the claim that the cited reports are broad enough to carry. A country is at war on its own
    soil only: ships attacked off its coast carry it to 4 and no further."""
    rows = [row for row in rows if not is_estimate(row)]
    days = {row["publishedAt"][:10] for row in rows}
    ashore = {row["publishedAt"][:10] for row in rows if not row.get("atSea")}
    names = [{"source": row["origin"], "title": row.get("title") or "", "summary": row.get("note")}
             for row in rows if not is_weak(row)]
    broad = (len({name.casefold() for name in independent_sources(names)}) >= 2
             or any(row["grade"][:1] == "A" and not is_weak(row) for row in rows))
    if claim >= 5 and len(ashore) >= 4 and broad:   # "most days of the past week"
        return 5
    if claim >= 4 and len(days) >= 2 and broad:
        return 4
    return min(claim, 3)


def severity(row, theatre):
    """The collector's severity, or the same rule applied now: archived rows do not carry one."""
    if isinstance(row.get("severity"), (int, float)):
        return row["severity"]
    return severity_of(row["title"], row["note"], theatre, row["label"], row["grade"])


def theatres_of(row):
    """The theatres a report is evidence for: the one it is filed under and any other its headline names.

    A country mentioned only in the summary does not count, or a story on Lebanon becomes evidence on Yemen. A ship
    attacked at sea is not evidence on the Gulf state it was near (see SCOPE), but the waters off Basra belong to Iraq,
    which an official notice says only in its text.
    """
    title, note = row["title"], row["note"]
    # The drafting model's reading of the story, or the Situation monitor's own scope, comes before the headline rule.
    off = row["off"] if isinstance(row.get("off"), bool) else off_theatre(title, note)
    if sports_feature(title) or off:
        return "", set()
    home = classify_theatre(title, note) if theatre_matched(title, note) else canon(row["theatre"])
    notice = bool(UKMTO_NOTICE.match(title))
    if notice:
        named = {"iraq"} if re.search(dict(THEATRES)["iraq"], note, re.I) else set()
    else:
        named = {key for key, rx in THEATRES if re.search(rx, title, re.I)}
        if SHIP_HIT_AT_SEA.search(title):
            named.discard("gulf")
    # The collector files unmatched items under "gulf", so trust that tag only when nothing else matches.
    if home in THEATRE_IDS and (home != "gulf" or not named):
        named.add(home)
    return home, named


SHIP = r"\b(?:(?:super)?tankers?|(?:war)?ships?|vessels?|(?<!aircraft )carriers?|freighters?|dhows?|(?<!Fifth )(?<!5th )fleet)\b"
SHIP_ATTACKED = re.compile(
    rf"(?=.*{SHIP})"
    r"(?=.*\b(?:hits?|struck|strikes? on|attack\w*|projectiles?|explo\w+|ablaze|on fire|fire (?:on|aboard)|burn\w*|sunk|sinks?|seiz\w*|hijack\w*|boarded|target(?:s|ed|ing)|damaged|incident)\b)", re.I)
ONSHORE_SITE = r"(?:terminal|refinery|port|depot|airport|base|facility|plant|harbou?r|berth)s?\b"
AT_A_SITE = re.compile(rf"\b{ONSHORE_SITE} (?:(?:was|is|were) )?(?:hit|struck|attacked|targeted|bombed)\b"
                       rf"|\b(?:on|at|in|inside) (?:(?!near\b|off\b)[\w'’-]+ ){{0,4}}{ONSHORE_SITE}", re.I)
SEA_PLACE = r"(?:off|near|outside|(?:north|south)?(?:east|west)(?:ern)?|north(?:ern)?|south(?:ern)?|coast|waters)"
DISTANCE = re.compile(r"(\d[\d,]*(?:\.\d+)?)[ -]?(nm\b|nautical miles?\b|miles?\b|km\b|kilomet\w+)", re.I)
IN_NM = {"n": 1, "m": 0.869, "k": 0.54}
NOTICE_KIND = re.compile(r"UKMTO #?[\d-]+ · (?:Attack|Hijack|Boarding|Seizure)\b", re.I)
NOTICE_PLACE = re.compile(r"\bincident (?:(?P<far>\d+(?:\.\d+)?) ?NM [\w-]+ of|(?:with)?in|at) (?P<place>[^.]{3,60})", re.I)


def near_coast(text):
    """False when the text puts the event further out than COAST_NM."""
    return all(float(n.replace(",", "")) * IN_NM[unit[0].lower()] <= COAST_NM for n, unit in DISTANCE.findall(text))


def off_coast(text, terms):
    return re.search(rf"\b{SEA_PLACE}\b[^;:]{{0,30}}?{terms}|{terms}(?:['’]s)? (?:\w+ )?(?:waters|coast|anchorage)\b", text, re.I)


def in_port(text, terms):
    """"Tanker hit at Jizan": the ship was in the place itself, not in its waters."""
    return re.search(rf"\b(?:at|in|inside) (?:the )?(?:port of )?{terms}(?!(?:['’]s)? (?:\w+ )?(?:waters|coast|anchorage))", text, re.I)


# "Tankers hit off Iraq, UAE as Iran steps up attacks": the UAE belongs to the list before it.
LISTED = re.compile(rf"(?:{'|'.join(t for _, t in STATES.values())})(?: Arabia)? (?:as|after|amid|while|before)\b", re.I)


def aimed_at(text, terms):
    """"Drone attack on Fujairah halts tanker loading": the place was the target, whatever happened to ships there."""
    return re.search(rf"\b(?:attack\w*|strikes?|struck|hits?) (?:on )?(?:\w+['’]s )?{terms}(?: Arabia)?(?:(?:['’]s)? {ONSHORE_SITE}|(?=$|,| (?:in|halts?|disrupts?|shuts?|stops?|forces?|damages?|kills?|injures?)\b))", text, re.I)


def attacks_in(clause):
    """The parts of a clause that each tell of an attack of their own. "Tankers hit off Iraq and UAE" is one, and
    "tanker hit off Oman and drones strike Kuwait" is two."""
    out = []
    for part in re.split(r"\s(?:as|while|amid|after|before)\s", clause, flags=re.I):
        head, *rest = re.split(r"\sand\s", part, flags=re.I)
        for tail in rest:
            subject = re.split(r"\s(?:in|by|from|following|during)\s|,", tail, maxsplit=1, flags=re.I)[0]
            if VIOLENCE.search(head) and (VIOLENCE.search(subject) or re.search(SHIP, subject, re.I)):
                out.append(head)
                head = tail
            else:
                head += " and " + tail
        out.append(head)
    return out


def states_named(title):
    """{country: whether the report is of a ship attacked off its coast} for the countries a headline names.

    Who owns the ship says nothing of where it was hit: "Qatari tanker struck off Oman" is Oman's, and the same tanker
    struck in Hormuz is no country's."""
    clauses, out = [], {}
    for part in re.split(r"[,;:]\s", title):   # "tankers hit off Iraq, UAE": a word or two, or a place, carries on the clause before it
        if clauses and (len(part.split()) < 3 and not SHIP_ATTACKED.search(part) or re.match(SEA_PLACE + r"\b", part, re.I) or DISTANCE.match(part) or LISTED.match(part) or re.search(r"\bsays?$", part, re.I)):
            clauses[-1] += ", " + part
        else:
            clauses.append(part)
    for part in clauses:
        mixed = SHIP_ATTACKED.search(part)
        # "Tanker hit off Oman as drones strike Kuwait": the two halves are judged apart.
        pieces = attacks_in(part) if mixed else [part]
        for piece in pieces:
            at_sea = mixed and not AT_A_SITE.search(piece)
            for key, (_, terms) in STATES.items():
                if not re.search(terms, piece, re.I):
                    continue
                if not at_sea or aimed_at(piece, terms) or SHIP_ATTACKED.search(piece) and in_port(piece, terms) or VIOLENCE.search(piece) and not SHIP_ATTACKED.search(piece) and not off_coast(piece, terms):
                    out[key] = False   # on its soil, which outweighs a ship in another clause
                elif (SHIP_ATTACKED.search(piece) or VIOLENCE.search(piece)) and off_coast(piece, terms) and near_coast(piece):
                    out.setdefault(key, True)
    return out


def named_states(title):
    return list(states_named(title))


def notice_states(title, note):
    """The same for an official shipping notice, which gives the place in its text: "an incident 9NM north of Sohar, Oman"."""
    found = NOTICE_PLACE.search(note) if NOTICE_KIND.match(title) else None
    if not found or found["far"] and float(found["far"]) > COAST_NM:
        return {}
    # The town comes first. An early version of one notice put Fujairah in Oman.
    first = min(((m.start(), key) for key, (_, terms) in STATES.items() if (m := re.search(terms, found["place"], re.I))), default=None)
    return {first[1]: bool(found["far"])} if first else {}


VIOLENCE = re.compile(r"\b(?:kill(?:s|ed|ing)?|dead|dies|wound(?:s|ed)|injur(?:es|ed)|air ?strikes?|strikes?|struck|hits?|shell(?:s|ed|ing)|"
                      r"raids?|attack(?:s|ed)?|intercept(?:s|ed)?|shot down|downed|fired (?:at|on|towards?)|clash(?:es)?|explo\w+|blasts?)\b", re.I)
# A toll since the war began, a fear or a plan says nothing of what happened that day.
NOT_THAT_DAY = re.compile(r"\b(?:toll (?:\w+ ){0,3}(?:pass|reach|top|exceed|near)\w*|(?:pass|reach|top|exceed)\w* \d+,\d{3}|\d+,\d{3} \w+ killed|"
                          r"since (?:the|october|20\d\d)|genocid\w*|fears?|risks?|could|would|should|must|may|weigh\w*|plans?|threat\w*|warns?|ready to|"
                          r"vows?|hunger strikes?|mistake|key to|how|why|what|year[s]? of|in 20\d\d)\b", re.I)


def carried_out_by(key, title):
    """A country's own strike abroad ("Saudi airstrike kills 12 in Yemen") is no event on its soil."""
    return key in STATES and bool(re.search(rf"{STATES[key][1]}(?:-led)?(?: coalition)? (?:air ?)?(?:strikes?|attacks?|raids?)\b", title, re.I))


def pick(rows, theatre):
    """Up to PER_THEATRE rows: the gravest first, spread over the week, then the newest. At most PER_STORY per story,
    and per incident that several outlets report on one day in much the same words, unless the report is graver."""
    newest = sorted(rows, key=lambda r: r["publishedAt"], reverse=True)
    # The criteria turn on the gravest events, so those reach the model before routine business news. Between equals, a
    # story filed under this theatre comes before one that only names it.
    gravest = sorted(newest, key=lambda r: (not strong(r), -r["severity"], r["home"] != theatre,
                                            GRADE_RANK.get(r["grade"][:1], 3)))
    picked, stories, titles, days = [], {}, [], {}

    def take(ranked, limit, per_day=PER_THEATRE):
        for row in ranked:
            if len(picked) >= limit:
                return
            if row in picked:
                continue
            story, day, words = row["story"], row["publishedAt"][:10], event_tokens(row["title"])
            # Alike when most of its own words are already there, so a report that adds something new is kept.
            alike = sum(1 for seen, other, grave in titles
                        if seen == day and grave >= row["severity"] and len(words & other) >= max(2, 0.5 * len(words)))
            if story and stories.get(story, 0) >= PER_STORY or alike >= PER_STORY or days.get(day, 0) >= per_day:
                continue
            stories[story] = stories.get(story, 0) + 1
            days[day] = days.get(day, 0) + 1
            titles.append((day, words, row["severity"]))
            picked.append(row)

    # The highest levels ask what happened on most days of the week. So each day's own violence comes first, before the
    # tolls, killings of leaders and comment that rank higher, and one busy day must not fill the list.
    take(sorted((r for r in gravest if strong(r) and r["severity"] >= 3 and (theatre in STATES or r["home"] == theatre)
                 and VIOLENCE.search(r["title"]) and not NOT_THAT_DAY.search(r["title"]) and not carried_out_by(theatre, r["title"])),
                key=lambda r: -min(r["severity"], 4)), 8, per_day=1)
    take([r for r in gravest if strong(r) and r["severity"] >= 2], GRAVEST, per_day=GRAVEST_PER_DAY)
    take([r for r in newest if strong(r) and r["severity"] >= 2], PER_THEATRE)
    # A quiet theatre: politics from strong sources, then events that only weak ones report.
    take([r for r in newest if strong(r)], PER_THEATRE - 2)
    take([r for r in newest if r["severity"] >= 2], PER_THEATRE)
    take(gravest, PER_THEATRE)
    return picked


def evidence_rows(feed, archive, situation, holds, now):
    """Every report that may serve as evidence, one per link and before any cap, as (row, its theatre fields, its full note)."""
    candidates = []
    undated = {row.get("url") for row in feed.get("items", []) if row.get("undated")}
    for row in list(feed.get("items", [])) + list(archive.get("items", [])):
        if row.get("undated") or row.get("url") in undated:   # nobody confirms its date (publisher_dates.py)
            continue
        candidates.append({
            "title": row.get("title"), "url": row.get("url"), "publisher": row.get("source"),
            "publishedAt": row.get("publishedAt") or row.get("t"), "origin": row.get("reportingOrigin"),
            "grade": row.get("grade"), "label": row.get("label"), "story": row.get("story"),
            "note": row.get("summary"), "theatre": row.get("theatre"), "severity": row.get("severity"),
            "off": bool(row.get("offTheatre")) if "offTheatre" in (row.get("aiOverrides") or {}) else None,
        })
    for event in situation.get("events", []):
        reports = event.get("reports", [])
        # Withhold a cluster if any of its reports is under review.
        if any(not news_url_allowed(row, holds) for row in reports):
            continue
        scope = event.get("scope")
        for row in reports:
            candidates.append({
                "title": row.get("title"), "url": row.get("url"), "publisher": row.get("publisher"),
                "publishedAt": row.get("publishedAt"), "origin": row.get("origin"),
                "grade": "A2" if row.get("kind") == "official" else "", "label": row.get("kind"),
                "story": event.get("id"), "note": row.get("excerpt"),
                "theatre": scope if scope in ("hormuz", "redsea") else None,
                "off": False if scope in ("hormuz", "redsea") else None,
            })

    seen = set()
    disputed = contested_urls(feed, archive)
    for row in candidates:
        link = moderation_url(row["url"])
        if link in disputed:
            continue
        published = parse_time(row["publishedAt"])
        publisher = re.sub(r"\s+", " ", str(row["publisher"] or "")).strip()
        title = re.sub(r"\s+", " ", str(row["title"] or "")).strip()[:300]
        if not link or link in seen or not title or not publisher or not published:
            continue
        if not news_url_allowed(row, holds) or not now - EVIDENCE_WINDOW <= published <= now + timedelta(minutes=5):
            continue
        seen.add(link)
        full = re.sub(r"\s+", " ", str(row["note"] or "")).strip()
        yield {"title": title, "url": link, "publisher": publisher, "publishedAt": iso(published),
               "origin": row["origin"] or publisher.split(" (via ", 1)[0], "grade": row["grade"] or "",
               "label": row["label"] or "", "story": row["story"], "note": full[:200]}, row, full


def current_reports(feed, archive, situation, holds, now):
    """{link: report} with no cap, to find a cited page that has been updated since it was read. `theatres` are the
    buckets gather_evidence would put it in."""
    out = {}
    for clean, row, _ in evidence_rows(feed, archive, situation, holds, now):
        home, matched = theatres_of({**clean, "theatre": row["theatre"], "off": row["off"]})
        grave = severity({**clean, "severity": row.get("severity")}, home) >= 2
        out[clean["url"]] = {**clean, "theatres": sorted(k for k in matched if k == home or grave)}
    return out


def gather_evidence(feed, archive, situation, holds, now, shipping=None, states=False):
    """Return {theatre: [rows]} with ids unique across theatres; with `states`, each country in STATES as well. `shipping` is data/portwatch.json: its estimates come first."""
    keys = THEATRE_IDS + (STATE_IDS if states else ())
    buckets, notices = {key: [] for key in keys}, set()
    for clean, row, full in evidence_rows(feed, archive, situation, holds, now):
        title = clean["title"]
        # One shipping notice reaches the desk by several routes; it is one report.
        if notice := UKMTO_NOTICE.match(title):
            if notice.group(1) in notices:
                continue
            notices.add(notice.group(1))
        home, matched = theatres_of({**clean, "theatre": row["theatre"], "off": row["off"]})
        clean["severity"] = severity({**clean, "severity": row.get("severity")}, home)
        clean["home"] = home
        for key in matched:
            # A story filed elsewhere is evidence here only if it reports an event, not a passing mention.
            if key == home or clean["severity"] >= 2:
                buckets[key].append(clean)
        if states and home and clean["severity"] >= 2:
            for key, at_sea in (notice_states(title, full) if notice else states_named(title)).items():
                buckets[key].append({**clean, "atSea": True} if at_sea else clean)

    measured, number = estimates(shipping, now) if shipping else {}, 0
    for key in keys:
        rows = [row for row in measured.get(key, []) if news_url_allowed(row, holds)] + pick(buckets[key], key)
        buckets[key] = [{**row, "id": number + n} for n, row in enumerate(rows, 1)]
        number += len(buckets[key])
    return buckets


def chokepoint_floor(theatre, snapshot):
    points = snapshot.get("chokepoints") or {}
    return max((LADDER_FLOOR.get((points.get(c) or {}).get("ladder"), 0) for c in CHOKE.get(theatre, ())), default=0)


def strait_floor(state, snapshot):
    """The Gulf states lie on Hormuz or behind it: none is rated more than one step below the strait's own minimum."""
    return max(chokepoint_floor("hormuz", snapshot) - 1, 0) if state in MEMBERS["gulf"] else 0


QUIET = "No material incident on its soil or off its coast in this week's reports."
KEPT = "Kept from the last review that rated it."   # the newest review gave no answer, so nothing is said of this week's reports


UNCONFIRMED = "Reports of an attack are not yet confirmed."


def with_strait(states, snapshot, now, before):
    """Publish the higher of each country's own rating, kept as `own`, and the strait's minimum.

    Plain arithmetic on the published strait status, so it runs on every refresh and its words never outlive that status.
    `before` is the countries as last published. Returns whether anything changed.
    """
    ladder, changed = ((snapshot.get("chokepoints") or {}).get("hormuz") or {}).get("ladder"), False
    says = {"Conditional": "open with conditions"}.get(ladder, str(ladder).lower())
    for key, row in states.items():
        was, old = before.get(key) or {}, {k: row.get(k) for k in ("level", "line", "own")}
        lifted = any(r.startswith("chokepoint floor") for r in row.get("reasons") or [])
        own, floor = row.get("own") or row.get("level"), strait_floor(key, snapshot)
        row["own"] = own
        if row.get("underFire") and floor <= row["level"]:   # escalation.py set this level and its words
            continue
        if floor > own:
            strait = f"The Strait of Hormuz, on its coast or on its way to sea, is {says}, which sets this minimum."
            quiet = UNCONFIRMED if row.get("unconfirmed") else KEPT if row.get("kept") else QUIET
            row.update(level=floor, refs=[], reasons=[f"chokepoint floor {floor}"], line=f"{quiet} {strait}" if (own == 1 or row.get("unconfirmed")) and not row.get("underFire") else strait)
        elif lifted:   # the strait no longer sets it, and its own reports come back with the next review
            row.update(level=own, refs=[], reasons=[f"criterion {own} met"], line=(KEPT if row.get("kept") else QUIET) if own == 1 else f"Level {own} on its own incidents. Hormuz no longer sets a higher minimum.")
        # A country first lifted by this rule has not become riskier since its last rating.
        if was.get("level") and was["level"] != row["level"] and not (floor > own and "own" not in was):
            row.update(prev=was["level"], changedAt=iso(now), trend="up" if row["level"] > was["level"] else "down")
        changed |= old != {k: row.get(k) for k in ("level", "line", "own")}
    return changed


def cited(refs, rows_by_id):
    if not isinstance(refs, list):
        return []
    return [rows_by_id[r] for r in dict.fromkeys(x for x in refs if type(x) is int) if r in rows_by_id]


def raises(prior, proposal, rows_by_id, now):
    """Whether a proposal would take a level to 3 or more that is not already met. Such a rise needs a second reading."""
    proposal = proposal if isinstance(proposal, dict) else {}
    level, rows = proposal.get("level"), cited(proposal.get("refs"), rows_by_id)
    if type(level) is not int or not 3 <= level <= 5 or not evidence_ok(rows):
        return False
    return supported(level, rows) > max(2, held_level(prior.get("lastMet"), now))


def decide(prior, proposal, rows_by_id, floor, now, second=None):
    """Apply the published rules to one proposal. Pure: no I/O and no model. `second` is the level that a second reading
    of the same reports gave: a level not already met is taken only as far as that."""
    proposal = proposal if isinstance(proposal, dict) else {}
    last_met = dict(prior.get("lastMet") or {})
    rows, claim, reasons = cited(proposal.get("refs"), rows_by_id), None, []
    level = proposal.get("level")
    if type(level) is int and 1 <= level <= 5:
        if not tidy(proposal.get("criterion")):
            reasons.append("no criterion stated, proposal ignored")
        elif not evidence_ok(rows):
            reasons.append(f"evidence rule failed for proposed level {level}")
        else:
            claim = supported(level, rows)
            if claim < level:
                reasons.append(f"lowered from {level}: too few days or independent sources for that level")
            agreed = claim if second is None else max(second, min(claim, held_level(last_met, now)))
            if claim > agreed:
                reasons.append(f"second reading: {claim} not confirmed")
                claim = agreed
            met = max(row["publishedAt"] for row in rows if not is_estimate(row))
            for step in range(1, claim + 1):
                last_met[str(step)] = max(last_met.get(str(step), ""), met)
    else:
        reasons.append("no assessment this run")

    held = 0
    for step, stamp in last_met.items():
        when = parse_time(stamp)
        if when and now - when < HOLD:
            held = max(held, int(step))
    new = max(claim or 0, held, floor) or None  # None: nothing to rate it on, which is not "calm"
    old = prior.get("level")
    if claim and new == claim:
        reasons.insert(0, f"criterion {claim} met")
    if held == new and held > (claim or 0):
        until = parse_time(last_met[str(held)]) + HOLD
        reasons.insert(0, f"held at {held}: criterion last met {last_met[str(held)][:10]}, hold until {iso(until)[:10]}")
    if floor == new and floor > (claim or 0):
        reasons.insert(0, f"chokepoint floor {floor}")
    since = prior.get("since") if new == old and prior.get("since") else iso(now)
    return {"level": new, "since": since, "lastMet": last_met, "reasons": reasons,
            "criterion": tidy(proposal.get("criterion")) if claim else "",
            "refs": rows if claim else []}


def grounded(text, rows):
    """Every number in the text must appear in the cited reports."""
    return not loose_figures(text, " ".join(f"{row['title']} {row['note']}" for row in rows), rows)


def optional_fields(proposal, rows_by_id):
    proposal = proposal if isinstance(proposal, dict) else {}
    trend, flag = proposal.get("trend"), proposal.get("flag")
    out = {"trend": trend if trend in ("up", "down", "flat") else None,
           "flag": flag if flag in ("alert", "opp") else None, "line": "", "gulf": None}
    rows = cited(proposal.get("refs"), rows_by_id)
    line = tidy(proposal.get("line"), 300)
    if line and rows and grounded(line, rows):
        out["line"] = line
    gulf = proposal.get("gulf")
    if isinstance(gulf, dict) and gulf.get("channel") in CHANNELS:
        text, support = tidy(gulf.get("text"), 220), cited(gulf.get("refs"), rows_by_id)
        if text and support and grounded(text, support):
            out["gulf"] = {"channel": gulf["channel"], "text": text}
    return out


def held_level(last_met, now):
    return max((int(step) for step, at in (last_met or {}).items() if (when := parse_time(at)) and now - when < HOLD), default=0)


def roll_up(theatres, states, prior, now):
    """A theatre of several countries takes the highest level among them, so the map and the list cannot disagree.

    `prior` is the theatres as last published. A level they still hold is kept until it runs out. A country without a
    rating, or one kept from an earlier review, never pulls its theatre down: where the theatre's own level rests on a report
    that names such a country, that level counts as well.
    """
    for key, members in MEMBERS.items():
        # The page stops showing a country rating after three days, so it stops counting here too.
        rated = {m: states[m]["level"] for m in members if (states.get(m) or {}).get("level")
                 and (at := parse_time(states[m].get("assessedAt"))) and now - at < timedelta(days=3)}
        row = theatres.get(key)
        if not rated or not isinstance(row, dict):
            continue
        own, held = row.get("level") or 0, (prior.get(key) or {}).get("lastMet") or {}
        top, stamp = max(rated.values()), now.strftime("%Y-%m-%dT%H:%M:%SZ")
        unread = {m for m in members if m not in rated or states[m].get("assessedAt") != stamp}
        whole = key == "gulf" and not any(unread & set(states_named(ref.get("title") or "")) for ref in row.get("refs") or [])
        # The Gulf states theatre is its countries and nothing else; the Red Sea is also a strait and a sea.
        level = max(top, held_level(held, now)) if whole else max(top, own)
        drivers = [m for m in members if rated.get(m) == level]
        if key == "gulf":
            steps = [states[m].get("lastMet") or {} for m in rated] + [held] + ([] if whole else [row.get("lastMet") or {}])
            row["lastMet"] = {str(n): at for n in range(1, 6) if (at := max((s.get(str(n), "") for s in steps), default=""))}
        row.pop("own", None)
        # What it would be without the strait's minimum, so it can come down again between reviews when the strait reopens.
        bare = max(states[m].get("own") or states[m]["level"] for m in rated)
        bare = max(bare, held_level(held, now)) if whole else max(bare, own)
        if key == "gulf" and level > bare:
            row["own"] = bare
        if drivers and (level != own or not row.get("line")):   # the words must describe the level shown
            lead = max((states[m] for m in drivers), key=lambda r: len(r.get("refs") or []))
            row.update(line=lead.get("line") or row.get("line", ""), refs=lead.get("refs") or [])
        if drivers:
            row["reasons"] = [f"highest of its countries: {', '.join(drivers)}", *(r for r in row.get("reasons") or [] if not r.startswith("highest of its countries"))]
        row.update(level=level, drivers=drivers, **({"assessedAt": stamp} if whole else {}))
    return theatres


def build_prompt(evidence, keys=THEATRE_IDS):
    table = "\n".join(f"{n}. {text}" for n, text in enumerate(CRITERIA, 1))
    blocks = []
    for key in keys:
        rows = [{k: row[k] for k in ("id", "publisher", "publishedAt", "grade", "label", "title", "note")}
                for row in evidence[key]]
        body = json.dumps(rows, ensure_ascii=False) if rows else 'No reports this week: reply {"level": null}.'
        blocks.append(f"## {key}\nCovers: {({**SCOPE, **STATE_SCOPE})[key]}.\n{body}")
    return (
        "Rate each theatre from 1 to 5 against these criteria, using only its numbered reports.\n"
        f"{table}\n"
        "Rules: rate only what is happening inside the area the theatre covers. Ignore spillover, price effects, "
        "statements, anniversaries and wars in other theatres, even when a report mentions them. Routine policy, such as a yearly "
        "budget, a minimum wage or a central bank meeting, is not a crisis. Take the highest "
        "level whose criterion is met by the reports you cite. Ordinary crime, accidents, business and diplomatic visits are "
        "not incidents. Good news is not a crisis: sanctions lifted, weapons removed, a deal or a return to normal never raises a "
        "level. Drones or missiles intercepted over a state's territory "
        "count as strikes on it. A blockade, siege or occupation counts every day the reports show it still in force, "
        "even with no new incident. Level 5 needs reports of fighting or strikes from at least four different days, level 4 from "
        "at least two, so cite every report that shows it. Fighting on the ground counts on each day it is reported, with or without a "
        "toll. Missiles and drones that were intercepted or did no harm do not count towards level 5: a week of them with one deadly day "
        "is level 4. In a sea lane, ships attacked on four days while traffic is far below normal is level 5. A criterion needs at least one source graded B3 or "
        "better, or two independent sources; partisan or state media alone cannot raise a level.\n"
        f"{ESTIMATE_RULE}\n"
        "For each theatre give: level; criterion (one sentence on how the cited reports meet it); refs "
        "(report ids from that theatre only); trend (up, down or flat); flag (alert, opp or null); line "
        "(at most 280 characters, what is happening now, attributed); gulf (channel: energy, shipping, "
        "trade, capital or security; text: at most 200 characters on how it could affect the Gulf, "
        "written conditionally; refs). Use no numbers that are not in the cited reports.\n"
        'Reply as {"theatres":{"<id>":{"level":3,"criterion":"...","refs":[1],"trend":"flat","flag":null,'
        '"line":"...","gulf":{"channel":"energy","text":"...","refs":[1]}}}}\n\n' + "\n\n".join(blocks)
    )


def snapshot_of(desk):
    try:
        return dict((desk.get("cols") or {}).get("snapshot") or [])["latest"]
    except (KeyError, TypeError, ValueError):
        return {}


def read_reply(text, keys):
    """Accept the theatres with or without the wrapper, and describe the reply if neither fits."""
    try:
        data = extract_json(text)
    except DraftError:
        data = {}
    reply = data.get("theatres", data)
    if isinstance(reply, dict) and any(key in reply for key in keys):
        return reply
    flat = re.sub(r"\s+", " ", text).replace("::", ": :")
    raise DraftError(f"Reply had no theatre assessments ({len(text)} characters; starts: {flat[:200]!r}; "
                     f"ends: {flat[-200:]!r})")


def run(models, now, data_dir=ROOT / "data", force=False, dry_run=False, holds=frozenset()):
    data_dir = Path(data_dir)
    path = data_dir / "theatre-levels.json"
    current = load_json(path, {})
    current = current if current.get("version") == 1 and current.get("method") == METHOD else {}
    made = parse_time(current.get("generatedAt"))
    if not force and made and now - made < MIN_INTERVAL:
        return "fresh"
    snapshot = snapshot_of(load_json(data_dir / "desk.json", {}))
    published = snapshot.get("theatres") or {}
    if not published:
        return "no published snapshot"
    evidence = gather_evidence(load_json(data_dir / "feed.json", {}), load_json(data_dir / "wire-archive.json", {}),
                               load_json(data_dir / "situation.json", {}), holds, now, load_json(data_dir / "portwatch.json", {}))
    if not any(not is_estimate(row) for rows in evidence.values() for row in rows):
        return "no recent reports"

    # The check is independent: neither the published level nor an earlier automated one is shown to
    # the model, and the hold builds only from this check's own history.
    stored = current.get("theatres", {})
    prior = {key: stored.get(key, {"level": None, "since": None, "lastMet": {}}) for key in THEATRE_IDS}

    # All or nothing: a failed batch keeps the previous result rather than letting its theatres decay.
    proposals, used = {}, []
    for start in range(0, len(THEATRE_IDS), BATCH):
        keys = THEATRE_IDS[start:start + BATCH]
        text, model = models.complete(build_prompt(evidence, keys), max_tokens=24000, task="analysis")
        reply = read_reply(text, keys)
        proposals.update({key: reply[key] for key in keys if key in reply})
        used.append(model)
    model = ", ".join(dict.fromkeys(used))

    theatres, history = {}, list(current.get("history", []))
    summary = {"agree": 0, "higher": 0, "lower": 0, "unassessed": 0}
    for key in THEATRE_IDS:
        rows_by_id = {row["id"]: row for row in evidence[key]}
        floor = chokepoint_floor(key, snapshot)
        result = decide(prior[key], proposals.get(key), rows_by_id, floor, now)
        level = (published.get(key) or {}).get("level")
        result["refs"] = [{k: row[k] for k in ("title", "url", "publisher", "publishedAt", "grade")}
                          for row in result["refs"][:5]]
        theatres[key] = {**result, **optional_fields(proposals.get(key), rows_by_id),
                         "published": level, "floor": floor}
        if prior[key].get("level") and result["level"] and prior[key]["level"] != result["level"]:
            history.insert(0, {"theatre": key, "from": prior[key]["level"], "to": result["level"],
                               "at": iso(now), "reasons": result["reasons"]})
        if result["level"] is None:
            summary["unassessed"] += 1
        elif type(level) is int:
            kind = "agree" if result["level"] == level else "higher" if result["level"] > level else "lower"
            summary[kind] += 1
            if kind != "agree":
                print(f"::notice::{key}: automated {result['level']} vs published {level}")
    history = [row for row in history
               if (parse_time(row.get("at")) or now) >= now - HISTORY_WINDOW][:HISTORY_LIMIT]
    output = {"version": 1, "method": METHOD, "mode": "shadow", "generatedAt": iso(now), "model": model,
              "summary": summary, "theatres": theatres, "history": history}
    if dry_run:
        print(json.dumps(output, ensure_ascii=False, indent=1))
        return "dry run"
    write_json(path, output)
    return "written"


def withdraw_held(data_dir, holds):
    """Remove a published level check whose references include a URL held after it was written."""
    path = Path(data_dir) / "theatre-levels.json"
    if holds and path.exists() and mentions_held(load_json(path, {}), holds):
        write_json(path, {})
        return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not args.dry_run and withdraw_held(ROOT / "data", held_news_urls()):
        print("Withdrew data/theatre-levels.json: it cites a held URL.")
    models = Models()
    models.timeout = MODEL_TIMEOUT
    if not models.available:
        print("No GEMINI_API_KEY, OPENAI_API_KEY or OPENROUTER_API_KEY set; skipping the shadow level check.")
        return 0
    import facts
    models.background = facts.block(facts.load(ROOT / "data", now_utc()))
    try:
        status = run(models, now_utc(), force=args.force, dry_run=args.dry_run, holds=held_news_urls())
    except DraftError as error:
        print(f"::warning::Shadow level check failed; keeping the previous result. {error}")
        return 0
    print(f"Shadow theatre levels: {status}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
