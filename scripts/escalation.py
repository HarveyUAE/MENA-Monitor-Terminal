#!/usr/bin/env python3
"""Decide, by rule, whether a large-scale campaign is under way, and write data/escalation.json.

No model is asked. A campaign starts when at least CAMPAIGN_ROOMS independent newsrooms, CAMPAIGN_STRONG of them graded B3
or better, report within CAMPAIGN_WINDOW that the attacker struck the target. It ends ACTIVE_FOR after the newest such report.
Everything fails open: without an active file the site behaves as it did before.
"""
import json
import re
import sys
from datetime import timedelta, timezone
from pathlib import Path

from ai_drafts import iso, load_json, now_utc, parse_time
from atomic_io import write_json
from claims import main_clause
from digest_quality import independent_sources, retrospective_feature
from fetch_feeds import contested_urls, held_news_urls, independent_report, moderation_url, news_url_allowed, sports_feature
from theatre_levels import KEPT, MEMBERS, STATES, held_level, strait_floor

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = "escalation.json"
VERSION = 1
CAMPAIGN_ROOMS = 8
CAMPAIGN_STRONG = 4
CAMPAIGN_WINDOW = timedelta(hours=6)
ACTIVE_FOR = timedelta(hours=48)
SINCE_ECHO = timedelta(hours=1)     # the first report needs another newsroom close behind: a re-dated page stands alone
GULF = ("SA", "AE", "QA", "KW", "BH", "OM")
GULF_TIME = timezone(timedelta(hours=4))
STRONG_GRADE = re.compile(r"^[AB][1-3]$")

# One row per campaign the site watches for. Only the Iran row is filled in.
CAMPAIGNS = (dict(
    set="iran", target="IR", theatres=("iran",),
    attackers={"US": r"\b(?:U\.S\.|US(?!\$)|USA|United States|American?|Trump|Pentagon|CENTCOM)(?![\w])",
               "IL": r"\b(?:Israel|Israeli|IDF|Netanyahu)\b"},
    places=r"Iran|Tehran|Mashhad|Isfahan|Esfahan|Natanz|Fordow|Tabriz|Shiraz|Kermanshah|Bandar Abbas|Bushehr|Kharg|Ahvaz|Qom|Arak|Khuzestan|Chabahar|Qeshm",
),)

# "Iran-backed militias" and a tanker under the blockade are not Iran itself.
NOT_THE_LAND = (r"(?![- ](?:backed|linked|aligned|flagged|supported|bound|made)\b)"
                r"(?!(?:ian)?(?:['’]s)? (?:(?:oil|navy|naval|cargo|missile|fast|attack|shadow) )?"
                r"(?:tankers?|vessels?|ships?|boats?|speedboats?|minelayers?|drones?|embass(?:y|ies)|consulates?|prox(?:y|ies)|network|fleet)\b)")
# A plan, a threat, a denial, a question, a look back or a comment says nothing of a strike that happened.
NOT_HAPPENED = re.compile(
    r"\?|\b(?:would|could|may|might|will|shall|should|can|if|whether|unless|plan\w*|weigh\w*|consider\w*|mull\w*|threat\w*|warn\w*|"
    r"vows?|vowed|fears?|ready|prepar\w*|poised|set to|about to|expected|likely|possible|possibility|prospect\w*|options?|alternative|green-?light\w*|"
    r"decid\w*|decision|debat\w*|urg\w*|call(?:s|ed|ing)? (?:for|on)|seek\w*|signal\w*|hint\w*|oppos\w*|reject\w*|not|no|never|"
    r"den(?:y|ies|ied|ial)|false|fake|rumou?rs?|unconfirmed|"
    r"how|why|what|who|when|where|analysis|explainer|opinion|editorial|review|recap|timeline|history|anniversary|lessons?|"
    r"last (?:year|month|week|spring|summer|autumn|winter|january|february|march|april|may|june|july|august|september|october|november|december)|"
    r"(?:in|since) (?:january|february|march|april|june|july|august|september|october|november|december|20[0-2][0-6])|ago|since|"
    r"(?:hours?|days?|weeks?|months?) (?:before|after)|(?:in|during) (?:a |his |its |the )?(?:[\w-]+ )?(?:speech|address|remarks|interview)|"
    r"(?:economic|diplomatic|propaganda|pressure|legal|information|media) (?:campaign|offensive|war|operation)|war ?games?|simulation|"
    r"investigation|probe|one year (?:on|after)|remember\w*|look(?:s|ing)? back|"
    r"first days?|cost\w*|aftermath|fallout|sanction\w*|tariffs?|cyber\w*|war powers|vot(?:e|es|ed|ing)|lawsuit|court)\b", re.I)
# A report that looks back from a truce or from talks retells a strike; one that says they broke down reports a new one.
CALM = re.compile(r"\b(?:truce|cease-?fire|armistice|peace (?:talks|deal)|talks)\b", re.I)
BROKEN = re.compile(r"\b(?:fail\w*|collaps\w*|br(?:eaks?|oke|oken|eaking)|shatter\w*|violat\w*|derail\w*|stall\w*|despite|amid|during|"
                    r"resum\w*|reignit\w*|relaunch\w*|renew\w*)\b", re.I)
# Wording that tells a campaign from one limited strike.
SCALE = re.compile(r"\b(?:waves?|large[- ]scale|major|massive|sweeping|wide[- ]ranging|war|campaign|offensive|"
                   r"(?:multiple|several|dozens of) (?:cities|targets|sites)|cities|across (?:Iran|the country)|"
                   r"(?:re)?launch(?:es|ed)? (?:[\w-]+ ){0,3}?(?:air ?)?strikes)\b", re.I)
SCALE_ROOMS = 3
# A halt reported as done, between these sides. A proposal, an appeal or a refusal is not one.
HALT = re.compile(
    r"\b(?:cease-?fire|truce)\b.{0,60}?\b(?:agreed|declared|announced|reached|takes? (?:effect|hold)|took (?:effect|hold)|in effect|"
    r"(?:comes?|came) into (?:effect|force)|begins|began)\b|"
    r"\b(?:agrees?|agreed|declares?|declared|announces?|announced|reach(?:es|ed)?) (?:to |on )?(?:an? )?(?:[\w-]+ ){0,3}?(?:cease-?fire|truce)\b|"
    r"\b(?:halts?|halted|stops|stopped|ends|ended|suspends?|suspended|pauses|paused) (?:(?:all|the|their|its) )?(?:[\w’'-]+ ){0,2}?"
    r"(?:strikes|attacks|war|bombing|campaign|hostilities|fighting)\b|"
    r"\b(?:strikes|attacks|bombing|fighting|hostilities)\b(?: (?:on|against) \w+)? (?:are |have been |were )?(?:halted|stopped|suspended|paused|ended)\b", re.I)
NOT_DONE = re.compile(
    r"\?|\b(?:would|could|may|might|will|shall|should|if|whether|unless|until|propos\w*|urg\w*|call(?:s|ed|ing)? (?:for|on)|seek\w*|push\w*|"
    r"want\w*|offer\w*|demand\w*|appeal\w*|hop(?:e|es|ed|ing)|consider\w*|draft|plan\w*|condition\w*|mull\w*|weigh\w*|talks on|"
    r"reject\w*|refus\w*|den(?:y|ies|ied|ial)|not|no|never|without|fail\w*|collaps\w*|broke\w*|breach\w*|violat\w*|rumou?r\w*|false|"
    r"vows?|anniversary|ago|last (?:year|month|june|march)|20[0-2][0-6])\b", re.I)
OTHER_WAR = re.compile(r"\b(?:Gaza|Hamas|Lebanon|Hezbollah|Yemen\w*|Houthis?|Ukraine|Russia\w*|Sudan|Syria)\b", re.I)
# "Iran war live:", "BREAKING NEWS:" and the like say nothing by themselves.
LEAD_IN = re.compile(r"^(?:[^:;]{0,40}?\b(?:live|latest|breaking|updates?|war|crisis|conflict|news)\b[^:;]{0,20}:\s*)+", re.I)

STRIKES = r"(?:air ?)?(?:strikes?|attacks?|bombing(?: campaign)?|bombardment|campaign|assault|offensive|war|operation)"
ADJ = r"(?:[\w’'-]+ ){0,5}?"


def _patterns(campaign):
    """The ways a headline says the strike happened, built from one campaign row."""
    actor = "(?:" + "|".join(campaign["attackers"].values()) + ")"
    # "US and Israel", "US-Israeli", "Israel, US".
    actors = rf"{actor}(?:(?:\s*(?:,|and|&|-|–|/)\s*){actor})*(?:['’]s?)?"
    land = rf"(?:(?i:the )?(?:{campaign['places']})(?:ian|i)?(?![a-z]){NOT_THE_LAND})"
    join = r"(?:\s+(?i:joint|jointly|have|has|now|again|both|forces?|military|army|air force|says? it))*"
    verb = r"(?i:strikes?|struck|hits?|bombs?|bombed|attacks?|attacked|pounds?|pounded|pummels?|pummelled|raids?|raided)"
    starts = r"(?i:launch(?:es|ed|ing)?|relaunch(?:es|ed)?|begins?|began|starts?|started|resumes?|resumed|renews?|renewed|conducts?|conducted|carr(?:y|ies|ied) out|unleash(?:es|ed)?)"
    return [re.compile(p) for p in (
        # US and Israel strike Iran
        rf"{actors}{join}\s+{verb}\s+(?:(?i:targets?|sites?|cities|facilities|series of targets)\s+(?i:in|across)\s+)?{land}",
        # US launches large-scale strikes on Iran
        rf"{actors}{join}\s+{starts}\s+(?i:{ADJ}{STRIKES})\s+(?i:{ADJ})(?i:on|against|in|across|inside)\s+{land}",
        rf"{actors}{join}\s+{starts}\s+(?i:{ADJ}{STRIKES})\s+(?i:on|against|in|across|inside)\s+{land}",
        rf"{actors}{join}\s+{starts}\s+(?i:operation)\s+{ADJ}(?i:against|on)\s+{land}",
        # US-Israeli strikes on Iran's Mashhad target ...
        rf"{actors}\s+(?i:{ADJ})(?i:air ?strikes?|strikes?|attacks?)\s+(?:(?i:on|against|in|across)\s+{land}(?:['’]s)?(?:\s+[\w’'-]+){{0,3}}?\s+)?"
        rf"(?i:rock|rocks|hit|hits|pound|pounds|slam|slams|kills?|destroys?|damages?|targets?)\b(?=.*{land}|(?<=Iran)\b)",
        # Tehran hit by US-Israeli strikes
        rf"{land}(?:['’]s \w+)?\s+(?i:(?:is |was |has been |comes )?(?:hit|struck|bombed|attacked|pounded|under (?:heavy )?(?:attack|fire|bombardment)))\s+(?i:by|from)\s+(?i:{ADJ}){actor}",
    )]


def happened(title, campaign, patterns):
    """The attackers a headline's main clause says struck the target, or an empty set."""
    if CALM.search(title or "") and not BROKEN.search(title):
        return set()
    clause = LEAD_IN.sub("", main_clause(LEAD_IN.sub("", title or "")))
    if NOT_HAPPENED.search(clause) or not any(p.search(clause) for p in patterns):
        return set()
    return {code for code, terms in campaign["attackers"].items() if re.search(terms, clause)}


def tells_of_campaign(title):
    """Whether a headline itself reports a campaign strike, or Iranian fire on a Gulf state."""
    return any(happened(title, c, _patterns(c)) for c in CAMPAIGNS) or bool(states_under_fire(title))


def halt_report(title, campaign):
    """Whether a headline reports, as done, a halt between the campaign's sides."""
    text = LEAD_IN.sub("", title or "")
    return bool(HALT.search(text) and not NOT_DONE.search(text) and not OTHER_WAR.search(text)
                and re.search(campaign["places"] + r"|Iran", text)
                and any(re.search(terms, text) for terms in campaign["attackers"].values()))


def halted_at(rows):
    """When two newsrooms, one of them B3 or better, had reported a halt, or None. `rows` are halt reports, oldest first."""
    for end, _ in rows:
        window = [r for w, r in rows if end - CAMPAIGN_WINDOW <= w <= end]
        if rooms(window) >= 2 and strong_rooms(window):
            return end
    return None


# --- reach: which Gulf states Iran has fired on

FIRE = r"(?:(?:ballistic |cruise )?missiles?|drones?|UAVs?|projectiles?|attacks?|strikes?|barrages?|salvos?|debris|shrapnel|aggression|interceptions?)"
IRAN = re.compile(r"\b(?:Iran(?:ian|['’]s)?(?![- ](?:backed|linked|aligned|flagged|supported)\b)|Tehran|IRGC|Revolutionary Guards?)(?![a-z])")
HOUTHI = re.compile(r"\b(?:Houthis?|Yemen\w*|Ansar ?Allah)\b", re.I)
IRAQI = re.compile(r"\b(?:Iraqi (?:militia\w*|armed (?:groups?|factions?))|from Iraq|Kata['’]?ib|Hashd|PMF|Popular Mobili[sz]ation|"
                   r"Islamic Resistance in Iraq)\b", re.I)
AFLOAT = re.compile(r"\b(?:tankers?|ships?|vessels?|boats?|carriers?|freighters?)\b", re.I)
ON_IRAN = re.compile(r"\b(?:strikes?|attacks?|war|campaign|offensive|operation) (?:on|against) Iran\w*", re.I)
NOT_FIRED = re.compile(
    r"\?|\b(?:would|could|may|might|will|should|if|whether|plan\w*|threat\w*|warns?|warned|warning (?:of|against)|vows?|fears?|possible|prepar\w*|ready|"
    r"den(?:y|ies|ied|ial)|false|rumou?rs?|drills?|exercises?|last (?:year|month|june|march)|20[0-2][0-6]|anniversary|ago|how|why|what|analysis|"
    r"explainer|opinion|ceasefire|truce)\b", re.I)
AUTHORITY = re.compile(r"\b(?:ministry|minister|army|armed forces|military|defen[cs]e|civil defen[cs]e|government|authorit\w+|police|media office|"
                       r"spokesman|spokesperson|general staff|national guard|news agency)\b", re.I)


def _fire_patterns(terms):
    state = rf"(?:the )?(?:{terms})(?: Arabia)?"
    # "missiles at Saudi Arabia, Kuwait and Israel": the state may stand later in a list of places, but not past another clause.
    places = "|".join(STATES[k][1] for k in STATES)
    listed = rf"(?:(?:the )?(?:{places}|Israel|Jordan|Iraq)(?: Arabia)?(?:, | and |, and ))*"
    word = r"(?!(?:Iran\w*|from|as|after|amid|while|before|says?)\b)[\w’'-]+"
    # "Responds to" and "counters" tell of fire only when a missile, drone or attack on the state itself is the object.
    answered = (rf"(?:(?!claims?\b|reports?\b)[\w’'-]+ ){{0,3}}?{FIRE}\b"
                rf"(?!(?: [\w’'-]+){{0,2}}? (?:on|against|targeting) (?!its\b|the (?:country|kingdom)\b|{state}))")
    at = rf"(?:{word} ){{0,3}}?{listed}{state}\b"
    return [re.compile(p, re.I) for p in (
        # Kuwait's army intercepts missiles; Qatar says it is countering attacks
        rf"{state}(?:['’]s)?:?(?:[- ][\w’'-]+){{0,5}}? (?:intercept\w*|downs|downed|shoots? down|shot down|repel\w*|engag\w+(?! (?:Iran|Tehran|with|in)\b)|destroy\w*|confront\w*|thwart\w*|deals? with|dealt with)\b"
        rf"(?=.*\b{FIRE}\b|.*\btargets?\b)",
        rf"{state}(?:['’]s)?:?(?:[- ][\w’'-]+){{0,5}}? (?:counter\w*|responds? to|responding to) {answered}",
        # Bahrain confirms Iran attacks; condemns Iranian attacks on its territory
        rf"{state}(?: [\w’'-]+){{0,2}}? (?:confirms?|reports?) (?:\w+ )?(?:Iran\w*|Tehran)(?:['’]s)? (?:\w+ )?{FIRE}",
        rf"{state}(?: [\w’'-]+){{0,6}}? Iran\w*(?:['’]s)? (?:\w+ )?{FIRE} (?:on|against|targeting) its\b",
        # missiles fired at Bahrain, Iran attacks on the UAE
        rf"\b(?:{FIRE}|explosions?|blasts?|booms?|sirens?)\b(?: {word}){{0,6}}? (?:on|at|over|in|into|near|toward|towards|targeting|against|across|hits?|struck) {at}",
        # damage in Qatar after Iran interception
        rf"\b(?:damage|injur\w+|killed|dead|fatalit\w+)\b(?: {word}){{0,3}}? in {state}\b(?=.*\b{FIRE}\b)",
        # Dubai: one dead from debris
        rf"^{state}(?: [\w’'-]+)?:.*\b(?:debris|shrapnel|interception\w*)\b",
        # Dubai hit by missile; Doha under attack
        rf"{state}(?:['’]s \w+)? (?:(?:is |was |has been |comes )?(?:hit|struck|targeted|attacked)\b|under (?:\w+ )?(?:attack|fire)\b)",
        rf"{state}(?:['’]s)?(?: [\w’'-]+){{0,3}}? (?:hit|struck|targeted|attacked) (?:by|with) (?:\w+ )?{FIRE}\b",
        # Iran fires missiles at Kuwait; IRGC says it struck Oman, Bahrain
        rf"\b(?:Iran\w*|Tehran|IRGC)(?: says it)?(?: [\w’'-]+){{0,3}}? (?:attack(?:s|ed)?|strikes?|struck|targets?|targeted|hits?|fires? (?:\w+ ){{0,2}}at) {at}",
    )]


STATE_FIRE = {key: _fire_patterns(STATES[key][1]) for key in GULF}


def states_under_fire(title, summary=""):
    """The Gulf states a report says Iranian fire reached. Houthi fire is another war."""
    # "attacks on Iran" names the target of the other side, not who is firing.
    text = title + " " + (summary or "")
    if HOUTHI.search(text) or IRAQI.search(text) or not IRAN.search(ON_IRAN.sub(" ", text)):
        return set()
    parts = [p for p in LEAD_IN.sub("", title).split(";") if not NOT_FIRED.search(p)]
    return {key for key, patterns in STATE_FIRE.items()
            if any(p.search(part) for p in patterns for part in parts
                   if not (AFLOAT.search(part) and re.search(rf"\boff (?:the coast of )?(?:the )?(?:{STATES[key][1]})", part, re.I)))}


def authorities_word(title, summary, state):
    text = title + " " + (summary or "")
    return bool(AUTHORITY.search(text) and re.search(STATES[state][1], text))


def usable_rows(items, holds, now):
    """(published, row) for every dated, current report that may be counted."""
    disputed = contested_urls({"items": items, "events": []})
    out = []
    for row in items:
        url, title = row.get("url") or "", row.get("title") or ""
        when = parse_time(row.get("publishedAt") or row.get("t"))
        if (not url or not title or not row.get("source") or not when or when > now + timedelta(minutes=5)
                or row.get("undated") or row.get("contested") or moderation_url(url) in disputed
                or not news_url_allowed(row, holds) or sports_feature(title) or retrospective_feature(title)):
            continue
        out.append((when, row))
    return sorted(out, key=lambda p: (p[0], p[1]["url"]))


def rooms(rows):
    return len(independent_sources([r for r in rows if independent_report(r)]))


def strong_rooms(rows):
    return rooms([r for r in rows if STRONG_GRADE.match(r.get("grade") or "")])


def started_at(counted):
    """The first counted report of the first window that meets the rule, or None."""
    for end, _ in counted:
        window = [(w, r) for w, r in counted if end - CAMPAIGN_WINDOW <= w <= end]
        if len(window) < CAMPAIGN_ROOMS:
            continue
        rows = [r for _, r in window]
        wide = [r for r in rows if SCALE.search(f"{r['title']} {r.get('summary') or ''}")]
        if rooms(rows) >= CAMPAIGN_ROOMS and strong_rooms(rows) >= CAMPAIGN_STRONG and rooms(wide) >= SCALE_ROOMS:
            for when, row in window:
                if any(when <= w <= when + SINCE_ECHO and o["source"] != row["source"] for w, o in window):
                    return when
            return window[0][0]
    return None


def seconded(counted):
    """The newest counted report that a second newsroom reports too, so one stray line cannot keep the campaign open."""
    for end, _ in reversed(counted):
        if rooms([r for w, r in counted if end - CAMPAIGN_WINDOW <= w <= end]) >= 2:
            return end
    return None


def lead_event(events, counted):
    """The feed event carrying the most newsrooms that report the campaign."""
    told = {r["url"]: r for _, r in counted}
    best = None
    for event in events or []:
        if event.get("digestEligible") is False or not event.get("key"):
            continue
        rows = [told[url] for url in event.get("items") or [] if url in told]
        if rows:
            rank = (rooms(rows), strong_rooms(rows), event.get("severity") or 0, event.get("last") or "", event["key"])
            if best is None or rank > best[0]:
                best = (rank, event.get("eventId") or event["key"])
    return best[1] if best else None


def references(counted):
    newest_first = sorted(counted, key=lambda p: p[0], reverse=True)
    ranked = sorted(newest_first, key=lambda p: (p[1].get("grade") or "Z9"))
    out, seen = [], set()
    for when, row in ranked:
        name = row.get("reportingOrigin") or row["source"].removesuffix(" (via Google News)")
        if name in seen or not independent_report(row) or not row["url"].startswith("https://"):
            continue
        seen.add(name)
        out.append({"title": row["title"], "url": row["url"], "publisher": row["source"],
                    "publishedAt": iso(when), "grade": row.get("grade") or ""})
        if len(out) == 5:
            break
    return out


def reported_days(counted):
    """The Gulf days on which two independent newsrooms published a strike report."""
    days = {}
    for when, row in counted:
        days.setdefault(when.astimezone(GULF_TIME).date().isoformat(), []).append(row)
    return {day for day, rows in days.items() if rooms(rows) >= 2}


def _ahead(value, now):
    """Whether a stored time lies further ahead than a clock can be out."""
    at = parse_time(value)
    return bool(at and at > now + timedelta(minutes=5))


def detect(items, events, previous, now, holds=frozenset(), campaign=CAMPAIGNS[0]):
    """The whole rule. Pure: feed rows and the previous file in, the new file out."""
    previous = previous if isinstance(previous, dict) else {}
    patterns = _patterns(campaign)
    usable = usable_rows(items, holds, now)
    counted, attackers = [], {}
    for when, row in usable:
        who = happened(row["title"], campaign, patterns)
        if who and independent_report(row):
            counted.append((when, row))
            attackers[row["url"]] = who

    was = previous if previous.get("active") else None
    last = was and parse_time(was.get("lastMet"))
    if was and not (last and timedelta(minutes=-5) <= now - last <= ACTIVE_FOR and not _ahead(was.get("since"), now)):
        was = None
    since = parse_time(was.get("since")) if was else None
    if not since:
        was = None
        # A window whose newest report is already two days old starts nothing.
        since = started_at([(w, r) for w, r in counted if w >= now - ACTIVE_FOR - CAMPAIGN_WINDOW])
    if since:
        counted = [(w, r) for w, r in counted if w >= since]
        newest = seconded(counted)
        if was:
            newest = max(filter(None, (newest, parse_time(was.get("lastMet")))))
    if not since or not newest or now - newest > ACTIVE_FOR:
        ended = previous if previous.get("active") else previous.get("last")
        out = {"version": VERSION, "checkedAt": iso(now), "active": False}
        if isinstance(ended, dict):
            out["last"] = {k: v for k, v in ended.items() if k not in ("version", "checkedAt", "active", "last")}
            if out["last"].get("refs"):
                out["last"]["refs"] = [r for r in out["last"]["refs"] if news_url_allowed(r, holds)]
        return out

    was = was or {}
    # Reports age out of the feed, so what was counted before is kept.
    strike_days = sorted(set(was.get("strikeDays") or []) | reported_days(counted))
    us_days = sorted(set(was.get("usStrikeDays") or []) | reported_days([(w, r) for w, r in counted if "US" in attackers[r["url"]]]))
    # A halt newer than the last strike stands until a strike is reported after it.
    latest = max([newest, *(w for w, _ in counted)])
    halted = halted_at([(w, r) for w, r in usable
                        if w > latest and independent_report(r) and halt_report(r["title"], campaign)])
    stood = parse_time(was.get("halted"))
    if stood and not any(w > stood for w, _ in counted):
        halted = stood
    who = set(was.get("attackers") or []).union(*(attackers[r["url"]] for _, r in counted))
    voices = {}
    for when, row in usable:
        if when < since:
            continue
        for state in states_under_fire(row["title"], row.get("summary")):
            voices.setdefault(state, []).append(row)
    reach = set(was.get("reach") or [])
    for state, rows in voices.items():
        if rooms(rows) >= 2 or any(STRONG_GRADE.match(r.get("grade") or "") and r.get("label") != "aggregator"
                                   and authorities_word(r["title"], r.get("summary"), state) for r in rows):
            reach.add(state)
    out = {
        "version": VERSION, "checkedAt": iso(now), "active": True,
        "since": iso(since), "lastMet": iso(newest),
        "set": campaign["set"],
        "attackers": [k for k in campaign["attackers"] if k in who], "targets": [campaign["target"]],
        "theatres": list(campaign["theatres"]),
        "days": len(strike_days), "strikeDays": strike_days,
        "usDays": len(us_days), "usStrikeDays": us_days,
        "newsrooms": max(rooms([r for _, r in counted]), was.get("newsrooms") or 0),
        "reach": [k for k in GULF if k in reach],
        "leadEventId": lead_event(events, counted),
        "refs": references(counted) or [r for r in was.get("refs") or [] if news_url_allowed(r, holds)],
    }
    if halted:
        out["halted"] = iso(halted)
    return out


def read_active(data, now=None):
    """The published state while it is active, or None. A missing or unreadable file changes nothing."""
    try:
        state = json.loads((Path(data) / OUTPUT).read_text(encoding="utf-8"))
        ok = (state.get("version") == VERSION and state.get("active") is True
              and parse_time(state.get("since")) and parse_time(state.get("lastMet"))
              and not any(_ahead(state.get(k), now or now_utc()) for k in ("since", "lastMet", "checkedAt")))
    except (OSError, ValueError, AttributeError):
        return None
    return state if ok else None


def current(data, now):
    """read_active, and only while the file is fresh and the campaign is inside its 48 hours."""
    state = read_active(data, now)
    if not state:
        return None
    checked = parse_time(state.get("checkedAt"))
    fresh = checked and timedelta(minutes=-5) <= now - checked <= timedelta(hours=6)
    return state if fresh and now - parse_time(state["lastMet"]) <= ACTIVE_FOR else None


def gulf_date(value):
    at = parse_time(value).astimezone(GULF_TIME)
    return f"{at.day} {at:%B}"


NAMES = {"US": "US", "IL": "Israeli"}


def strikes_line(state):
    who = " and ".join(NAMES[k] for k in state.get("attackers") or [] if k in NAMES) or "Large-scale"
    halt = " A halt has since been reported." if state.get("halted") else ""
    return f"{who} strikes on Iran since {gulf_date(state['since'])}, reported by {state['newsrooms']} newsrooms.{halt}"


REASON = "large-scale strikes under way"
UNDER_FIRE = "reported under Iranian fire"
UNDER_FIRE_LEVEL = 3


def _moved(row, shown, now):
    """Stamp a move once. A level the page already shows keeps the stamp it has."""
    was = shown.get("level")
    if was and was != row["level"]:
        row.update(prev=was, changedAt=iso(now), trend="up" if row["level"] > was else "down")
    elif shown.get("changedAt"):
        row.update(prev=shown.get("prev"), changedAt=shown["changedAt"], trend=shown.get("trend", "flat"))


def escalate(snap, state, now, shown=None):
    """Apply an active campaign to a levels snapshot, in place. Returns whether anything changed.

    `shown` is the snapshot the page carries now, when `snap` is a review that is about to replace it.
    """
    shown = shown or snap
    before = json.dumps(snap, sort_keys=True)
    theatres, states = snap.get("theatres") or {}, snap.get("states")
    old_theatres, old_states = (json.loads(json.dumps(shown.get(k) or {})) for k in ("theatres", "states"))
    refs = [{k: r[k] for k in ("title", "url", "publisher", "publishedAt")} for r in state.get("refs") or []]
    for key in state.get("theatres") or []:
        row = theatres.get(key)
        if not isinstance(row, dict):
            continue
        met = dict(row.get("lastMet") or {})
        for step in map(str, range(1, 6)):
            met[step] = max(met.get(step, ""), state["lastMet"])
        row.update(level=5, lastMet=met, reasons=[REASON], line=strikes_line(state), refs=refs or row.get("refs") or [])
        row.pop("basis", None)
        row.pop("own", None)
        _moved(row, old_theatres.get(key) or {}, now)
    if states is not None:
        line = f"Reported under Iranian fire since {gulf_date(state['since'])}."
        for key in state.get("reach") or []:
            row = states.get(key)
            added = not row
            if row and (row.get("level") or 0) >= UNDER_FIRE_LEVEL and not row.get("underFire"):
                continue
            row = states.setdefault(key, {"lastMet": {}, "refs": [], "trend": "flat"})
            if not row.get("underFire"):
                row["own"] = row.get("own", row.get("level")) or 1     # its own rating, for when the campaign is over
                row["assessedAt"] = iso(now)
                if added:
                    row["added"] = True     # no review had rated it
            row.update(level=max(row.get("level") or 0, UNDER_FIRE_LEVEL), underFire=True, line=line, reasons=[UNDER_FIRE], refs=[])
            _moved(row, old_states.get(key) or {}, now)
        gulf = theatres.get("gulf")
        lifted = [k for k in state.get("reach") or [] if k in states]
        if isinstance(gulf, dict) and lifted and (gulf.get("level") or 0) < UNDER_FIRE_LEVEL:
            gulf.setdefault("liftedFrom", gulf.get("level") or 0)
            gulf.update(level=UNDER_FIRE_LEVEL, drivers=lifted, line=line, reasons=[UNDER_FIRE], refs=[])
            _moved(gulf, old_theatres.get("gulf") or {}, now)
    return json.dumps(snap, sort_keys=True) != before


def release(snap, now):
    """Take back what a campaign put on the Gulf states once it is over. Returns whether anything changed."""
    states = snap.get("states") or {}
    freed = [k for k, row in states.items() if isinstance(row, dict) and row.get("underFire")]
    for key in freed:
        row = states[key]
        floor, was = strait_floor(key, snap), row.get("level")
        added = row.pop("added", False)
        if added and not floor:
            del states[key]
            continue
        own = max(row.get("own") or 1, floor if added else 1)
        row.pop("underFire")
        level = max(own, floor)
        line = f"{KEPT} Level {own} on its own incidents." if own > 1 else KEPT
        row.update(own=own, level=level, kept=True, refs=[], line="Not rated by a review yet." if added else line,
                   reasons=["reports of fire have lapsed"])
        _moved(row, {"level": was}, now)
    gulf = (snap.get("theatres") or {}).get("gulf")
    drivers = set((gulf or {}).get("drivers") or [])
    if freed and isinstance(gulf, dict) and (gulf.get("reasons") == [UNDER_FIRE] or drivers and drivers <= set(freed)):
        tops = {k: states[k]["level"] for k in MEMBERS["gulf"] if (states.get(k) or {}).get("level")}
        was = gulf.get("level")
        level = max([*tops.values(), gulf.pop("liftedFrom", 0), held_level(gulf.get("lastMet"), now)]) or was
        leading = [k for k, n in tops.items() if n == level]
        gulf.pop("own", None)
        gulf.update(level=level, drivers=leading, refs=[], line=states[leading[0]]["line"] if leading else KEPT,
                    reasons=[f"highest of its countries: {', '.join(leading)}"] if leading else [f"criterion {level} met"])
        _moved(gulf, {"level": was}, now)
    return bool(freed)


def run(data, now, holds):
    data = Path(data)
    feed = load_json(data / "feed.json", {})
    previous = load_json(data / OUTPUT, {})
    checked = parse_time(feed.get("lastSuccessfulCheck"))
    # Holds do not stop the check: detect() leaves held URLs out, including from what the last file kept.
    if not feed.get("items") or not checked or now - checked > timedelta(minutes=90):
        print("Escalation check skipped: stale evidence.")
        return None
    state = detect(feed["items"], feed.get("events"), previous, now, holds)
    write_json(data / OUTPUT, state, separators=(",", ":"), newline=False)
    print(f"Escalation: {'active since ' + state['since'] + ', reach ' + ','.join(state['reach']) if state['active'] else 'none'}.")
    return state


if __name__ == "__main__":
    run(ROOT / "data", now_utc(), held_news_urls())
    sys.exit(0)
