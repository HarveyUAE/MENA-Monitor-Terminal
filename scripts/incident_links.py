"""Suggest alternative accounts of one incident without merging source evidence."""
from dataclasses import dataclass
from itertools import combinations
import re

from digest_quality import conflict
from story_links import key as title_hash


def _similarities(cache, now):
    """Read only the current bounded batch. Any invalid edge disables model support."""
    try:
        cutoff = {"gemini-embedding-2": .90, "openai/text-embedding-3-small": .80}[cache["model"]]
        keys, edges = cache["keys"], cache["edges"]
        if (not 0 <= now.timestamp() - cache["at"] < 7200
                or not isinstance(keys, list) or not isinstance(edges, list)
                or len(keys) > 60 or len(edges) > 120 or len(set(keys)) != len(keys)
                or not all(re.fullmatch("[a-f0-9]{64}", s) for s in keys)):
            return set()
        result = set()
        for i, j, score in edges:
            if (type(i) is not int or type(j) is not int or not 0 <= i < j < len(keys)
                    or type(score) not in (int, float) or not 0 <= score <= 1):
                return set()
            if score >= cutoff:
                result.add(frozenset((keys[i], keys[j])))
        return result
    except (TypeError, KeyError, ValueError, OverflowError):
        return set()


# Explicit places only. A theatre assignment or country is too broad.
PLACES = re.compile(
    r"\b(?:Hormuz|Bab (?:al|el)[ -]Mand[ae]b|Gulf of Oman|Gulf of Aden|Suez Canal|"
    r"Fujairah|Sohar|Duqm|Muscat|Khasab|Jebel Ali|Ras Laffan|Ras Tanura|Jazan|Jeddah|Yanbu|"
    r"Hodeidah|Mukalla|Basra|Suez|Port Sudan|Sharjah|Dubai|Abu Dhabi|Ajman|Riyadh|Doha|Manama|"
    r"Kuwait City|Tehran|Baghdad|Beirut|Damascus|Amman|Cairo|Alexandria|Khartoum|Gaza City|"
    r"Tel Aviv|Jerusalem|Istanbul|Ankara|Tripoli|Tunis|Algiers|Rabat|Casablanca)\b", re.I)
EXCLUDE = re.compile(
    r"\b(?:no|not|never|false|fake|den(?:y|ies|ied|ial)|refut\w*|reject\w*|debunk\w*|"
    r"unconfirmed|alleged|retract\w*|correction|revers\w*|warn\w*|threat\w*|fear\w*|may|might|"
    r"could|would|if|will|plans? to|planning|set to|scheduled|vows?|condemn\w*|probe|investigat\w*|trial|anniversary|"
    r"recap|roundup|updates|weekly|record|latest news|live|separate|meanwhile|elsewhere|"
    r"previous|another|other incident|rescind\w*|cancel\w*|withdraw\w*|last (?:week|month|year)|years? ago)\b|[?;|]|n['’]t\b", re.I)
NOTICE = re.compile(r"\bUKMTO\s*(?:(?:attack|warning|advisory|incident|report|no\.?)\s*){0,2}"
                    r"[:#-]?\s*(20\d\d[-/]\d{1,3}|\d{1,3}[-/](?:20)?\d{2}|\d{3})\b(?![-/])", re.I)
IMO = re.compile(r"\bIMO\s*(?:no\.?)?\s*[:#-]?\s*(\d{7})\b", re.I)
VESSEL = re.compile(r'''\b(?:M/?[TV]\s+["'‘“]?|(?:tanker|ship|vessel)\s+(?:(?:named|called) ["'‘“]?|["'‘“]))'''
                    r"([a-z0-9-]+(?:\s+(?!(?:hit|hits|struck|attacked|seized|detained|was|is|in|near|off|at|"
                    r"by|reports?|under|after|on|IMO|and|caught|catches|takes|targeted|damaged)\b)[a-z0-9-]+){0,2})", re.I)
SHIP = r"(?:(?:oil|cargo|commercial|merchant|container|chemical|gas|bulk|passenger|naval) )*(?:ships?|tankers?|vessels?|freighters?|carriers?)"
NUMBER_WORDS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
NUMBER = re.compile(r"\b(?:" + "|".join(NUMBER_WORDS) + r")\b")
ROAD_CRASH = re.compile(r"\b(?:road|traffic|highway|motorway) (?:accident|crash|collision)\b")
VEHICLE = re.compile(r"\b(?:truck|bus|van|car|motorcycle|taxi|train)\b")
CRASH_TALLY = re.compile(
    r"""^["'“‘]?(?:the|this) (?:road |traffic )?(?:accident|collision|crash) killed (\d{1,3}) """
    r"(?:(?:people|persons) )?and (?:wounded|injured|hurt) (\d{1,3})\b(?!,\d)", re.I)
ACTIONS = {
    "attack": r"struck|hit[s]?|attack(?:ed|s)?|targeted|strike[s]?|under fire",
    "seizure": r"seiz(?:ed|es|ure)|detained|boarded|hijacked",
    "collision": r"collid\w*|collision|crash\w*",
    "release": r"releas\w*|freed",
    "sinking": r"sank|sunk|sinks?",
}


@dataclass
class Lead:
    key: str
    title: str
    stamp: float
    facts: dict
    countries: set
    actors: set


def _lead(row, now):
    from fetch_feeds import reader_safe_title, to_utc, tag_geo, ROUNDUP_TITLE

    title = row.get("title") or ""
    # A single crash headline may end with "Latest updates on ... Road
    # accident". Keep checking the entire title for conflicts and other
    # exclusions, including live blogs and roundups about multiple incidents.
    screened = re.sub(r"(?<=:)\s*latest updates(?= on (?:[\w’-]+ ){1,4}(?:road|highway|street) (?:accident|crash|collision)$)",
                      "", NOTICE.sub("", title), flags=re.I)
    stamp = to_utc(row.get("publishedAt") or row.get("t"))
    if (not stamp or not -300 <= (now - stamp).total_seconds() <= 86400
            or row.get("label") == "analysis"
            or not reader_safe_title(title) or EXCLUDE.search(screened) or ROUNDUP_TITLE.search(title)):
        return None
    t = NUMBER.sub(lambda m: str(NUMBER_WORDS.index(m[0])), title.lower()).replace("lorry", "truck")
    places = set(PLACES.findall(t.replace("jizan", "jazan")))
    talks = re.search(r"\b(?:discuss(?:es|ed)?|spoke with|talks with|holds? talks|meets?|met)\b", t)
    if talks and re.search(r"\bgaza\b", t) and "gaza city" not in places:
        places.add("gaza")
    notices = NOTICE.findall(title)
    if len(places) > 1 or len(notices) > 1 or not (places or notices):
        return None
    facts = {}
    if places:
        facts["place"] = places.pop()
    if notices:
        # Reject apparent reference lists as well as unrelated counts.
        if (re.search(r"\d\s*(?:,|and|&)\s*(?:#|no\.?\s*)?\d", t)
                or len(re.findall(r"\bukmto\b", t)) > 1
                or re.search(r"\b\d{3}\s+(?:ships?|vessels?|tankers?|dead|injured)\b", t)):
            return None
        facts["notice"] = notices[0].replace("/", "-")
        notice_type = re.search(r"\bukmto\s+(warning|advisory)\b", t)
        if notice_type:
            facts["notice_type"] = notice_type[1]
        t = NOTICE.sub(lambda m: "ukmto attack" if "attack" in m[0] else "ukmto", t)
    # Distinguish deaths from injuries even when a headline changes word order.
    for field, unit, verb in (("dead", "dead|killed|die", "kills?|killed"),
                              ("hurt", "injured|hurt|wounded", "injures?|wounds?")):
        count = re.search(rf"\b(\d+) (?:(?:people|sailors|crew|civilians) )?(?:{unit})\b|\b(?:{verb}) (?:at least )?(\d+)\b", t)
        if count:
            facts[field] = count[1] or count[2]
    countries, actors = tag_geo(re.sub(r"\bSissi\b", "Sisi", title, flags=re.I))
    vehicles = set(VEHICLE.findall(t))
    days = set(re.findall(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", t))
    if days:
        facts["day"] = days
    if talks:
        from fetch_feeds import load_gazetteer
        # A named policy (e.g. Trump's Gaza plan) is not a participant.
        people = sorted(a for a in actors if load_gazetteer().entities[a]["type"] == "person"
                        and not re.search(rf"\b{re.escape(a.split()[-1])}['’]s (?:\w+ )?plan\b", t, re.I))
        if len(people) != 2 or notices or re.search(r"\b(?:reject|urge|call)s? (?:for )?talks\b", t):
            return None
        facts.update(action="talks", people=people)
        if re.search(r"\b(?:call|phone|telephone)\b", t):
            facts["channel"] = "phone"
        elif re.search(r"\b(?:in person|in-person|visit|meet|met|meeting)\b", t):
            facts["channel"] = "meeting"
    elif re.search(r"\bassassination\b", t):
        # Require the unusual action in both headlines. Original publisher
        # text can support the mechanism, never substitute for that action.
        detail = t + " " + (row.get("summary") or "")[:220].lower().split(". ")[0]
        if (not re.search(r"\b(?:blast|explosion|exploded|bombing)\b", detail)
                or re.search(r"\b(?:attempt\w*|shoot\w*|shot|gunmen|suspect arrested|arrest\w*)\b", t)):
            return None
        facts.update(action="assassination")
        for target in ("scientist", "judge", "minister", "journalist", "general", "commander"):
            if re.search(rf"\b{target}\b", t):
                facts["target"] = target
    elif ROAD_CRASH.search(t) or (vehicles and re.search(r"\b(?:crash\w*|colli\w*|accident|hits?|struck)\b", t)):
        if not facts.get("dead") or notices or re.search(r"\b(?:strike|attack|bomb|drone|explosion)\b", t):
            return None
        facts.update(action="road crash", vehicles=frozenset(vehicles))
        # Only a publisher's opening sentence may supply missing injuries.
        # It must name the crash and repeat the headline's death toll.
        sentence = re.split(r"[.!?\n]", (row.get("summary") or "").strip()[:300], maxsplit=1)[0]
        tally = CRASH_TALLY.match(sentence)
        if tally:
            if (tally[1] != facts["dead"] or facts.get("hurt", tally[2]) != tally[2]
                    or EXCLUDE.search(sentence) or set(PLACES.findall(sentence.lower())) - {facts["place"]}
                    or set(VEHICLE.findall(sentence.lower().replace("lorry", "truck"))) - vehicles):
                return None
            facts["hurt"] = tally[2]
        road = re.search(r"\b([A-Z][A-Za-z-]+) (?:Road|Highway|Street)\b", title)
        if road and road[1].lower() != facts["place"]:
            facts["road"] = road[1].lower()
    else:
        ships = re.findall(rf"\b{SHIP}\b", t)
        names, imos = VESSEL.findall(t), IMO.findall(t)
        if not names:
            # A title-case vessel name between its type and a passive verb.
            names = [name.lower() for name in re.findall(
                r"\b(?:[Tt]anker|[Vv]essel|[Ss]hip) ([A-Z][\w-]*(?: [A-Z][\w-]*){0,2}) "
                r"(?:was |is )?(?:seized|struck|attacked|detained|hijacked)\b", title)]
        if not (ships or names or imos or notices):
            # Named strategic facility strike in the same explicit location within 12h.
            fac = re.findall(r"\b(air\s?base|airbase|refinery|oil terminal|power plant|pipeline|embassy|patriot|radar)\b", t)
            atk = re.findall(r"\b(?:" + ACTIONS["attack"] + r")\b", t)
            multi_clause = bool(re.search(r"\b(?:and|while|also)\b.{0,25}\b(?:" + ACTIONS["attack"] + r")\b", t))
            if len(set(fac)) == 1 and atk and not multi_clause and not re.search(r"\b(?:trade|prices?|rates?|shares?|traffic)\b", t):
                facts["action"] = "facility-strike"
                facts["facility"] = re.sub(r"\s+", " ", fac[0]).replace("air base", "airbase")
                return Lead(row["eventKey"], title, stamp.timestamp(), facts, set(countries), set(actors))
            return None
        if max(map(len, (ships, names, imos))) > 1:
            return None
        if re.search(r"\b(?:refinery|terminal|base|hospital|airport|warehouse|power plant|pipeline|"
                     r"trade|prices?|rates?|shares?|traffic|crew change|attackers?)\b", t):
            return None
        actions = [a for a, pattern in ACTIONS.items() if re.search(rf"\b(?:{pattern})\b", t)]
        if (len(actions) > 1 or not (actions or notices)
                or len(re.findall(r"\b(?:" + ACTIONS["attack"] + r")\b", t)) > 1):
            return None
        if actions:
            facts["action"] = actions[0]
        if names:
            facts["name"] = names[0]
        if imos:
            facts["imo"] = imos[0]
        count = re.search(rf"\b(\d+) (?:more )?{SHIP}\b", t)
        if count:
            facts["ships"] = count[1]
            facts["additional"] = "more" in count[0]
            # Two ships attacking a target are not two ships under attack.
            if actions and actions[0] in {"attack", "seizure"} and not (
                    re.match(r" (?:were |reportedly |have been )?(?:struck|attacked|hit|targeted|seized|detained|under fire)\b", t[count.end():])
                    or re.search(r"\b(?:hits?|struck|attacked|attack on|targeted|seized|detained) $", t[:count.start()])):
                return None
        elif ships and not ships[0].endswith("s"):
            facts["ships"] = "1"
        for field, pattern in (("weapon", "mine|missile|drone|torpedo"),
                               ("type", "tanker|freighter|container|bulk|naval|passenger"),
                               ("direction", "north|east|south|west")):
            values = set(re.findall(rf"\b({pattern})s?\b", t))
            if len(values) > 1:
                return None
            if values:
                facts[field] = values.pop()
    return Lead(row["eventKey"], title, stamp.timestamp(), facts, set(countries), set(actors))


def _compatible(a, b):
    left, right = a.facts, b.facts
    common = left.keys() & right.keys()
    if any(left[k] != right[k] for k in common - {"additional", "vehicles"}):
        return False
    if "vehicles" in common:
        first, second = left["vehicles"], right["vehicles"]
        if not (first <= second or second <= first):
            return False
    # The year in a reference such as #258/26 is not a count of tankers.
    if conflict(NOTICE.sub("UKMTO", a.title), NOTICE.sub("UKMTO", b.title)):
        return False
    if left.get("action") != "talks" and (
            (a.actors - b.actors and b.actors - a.actors)
            or (a.countries - b.countries and b.countries - a.countries)):
        return False
    return True


def _pair(a, b, edges):
    if not _compatible(a, b):
        return None
    left, right = a.facts, b.facts
    common = left.keys() & right.keys()
    elapsed = abs(a.stamp - b.stamp)
    # "Two more" may be a later batch. Never promote it to an identity match.
    if (common & {"notice", "imo", "name"}
            and left.get("additional", False) != right.get("additional", False)):
        return None
    if "notice" in common:
        return "matched", "Same UKMTO reference " + left["notice"], False
    if not {"place", "action"} <= common or elapsed > 12 * 3600:
        return None
    place = left["place"].title().replace(" Of ", " of ")
    action = left["action"]
    ai = frozenset((title_hash(a.title), title_hash(b.title))) in edges
    if action == "facility-strike":
        if "facility" not in common:
            return None
        return "possible", f"{place} {left['facility']} strike reported in separate headlines", ai
    if action == "talks" and ai and elapsed <= 6 * 3600:
        return "possible", f"{' and '.join(left['people'])} in talks on {place}", True
    if action == "assassination" and ai and elapsed <= 3600:
        return "possible", f"Reports of an assassination and blast near {place}", True
    if action in {"talks", "assassination"}:
        return None
    if action == "road crash":
        if left["vehicles"] != right["vehicles"] or len(left["vehicles"]) < 2 or int(left["dead"]) < 2:
            return None
        return "matched", f"{place} crash involving {' and '.join(sorted(left['vehicles']))}, {left['dead']} dead", False
    if common & {"imo", "name"}:
        identifier = "IMO " + left["imo"] if "imo" in common else left["name"].title()
        return "matched", f"Same vessel ({identifier}), {action} in {place}", False
    # A ship count and attack in a narrow location can describe the same
    # set of reports, but do not identify the individual vessels.
    if ("ships" not in common or int(left["ships"]) < 2 or action not in ("attack", "seizure")
            or (left.keys() | right.keys()) & {"notice", "name", "imo"}):
        return None
    if elapsed > (8 if ai else 4) * 3600:
        return None
    return "possible", f"{place} {action} involving {left['ships']} vessels within hours", ai


def _mixed_crashes(leads):
    """A single complete headline must independently explain every partial account."""
    roads = [r for r in leads if r.facts.get("action") == "road crash"
             and 10 <= int(r.facts["dead"]) < 100
             and r.facts["place"] not in {"hormuz", "gulf of oman", "gulf of aden", "suez canal"}
             and not r.facts["place"].startswith("bab ")]
    proposed = {}
    for anchor in roads:
        facts = anchor.facts
        if len(facts["vehicles"]) != 2 or not int(facts.get("hurt", 0)):
            continue
        peers = [r for r in roads if abs(r.stamp - anchor.stamp) <= 12 * 3600
                 and (r.facts["vehicles"] == facts["vehicles"] or r.facts.get("hurt") == facts["hurt"])
                 and _compatible(anchor, r)]
        if not any(len(r.facts["vehicles"]) < 2 for r in peers) or len(peers) > 5:
            continue
        if any(abs(a.stamp - b.stamp) > 12 * 3600 or not _compatible(a, b) for a, b in combinations(peers, 2)):
            continue
        keys = frozenset(r.key for r in peers)
        reason = (f"{facts['place'].title()} road crash, {facts['dead']} dead. "
                  f"Accounts also agree on the vehicles ({' and '.join(sorted(facts['vehicles']))}) or the toll of {facts['hurt']} injured.")
        proposed[keys] = dict(kind="matched", reason=reason, keys=sorted(keys), ai=False)
    # Don't assign a partial account to one of two plausible crashes by input order.
    return [info for keys, info in proposed.items() if not any(keys & other for other in proposed if keys != other)]


# The notice time is publication time. A late report may describe a much
# earlier strike, so never resolve multiple candidates by nearest timestamp.
UKMTO_URL = re.compile(r"https://www\.ukmto\.org/recent-incidents\?incident=[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
ATTACK_NOTICE = re.compile(r"UKMTO #\d{3} · Attack · (Strait of Hormuz|(?:Central|Northern) Arabian Gulf)")
TRANSIT = re.compile(r"\btransit(?:ing| of)? (?:the )?(?:strait of )?hormuz\b", re.I)
JUBAIL = re.compile(r"\b(?:(\d{1,3})\s*(?:nm|nautical miles?)\s+)?(?:north[- ]?east|ne) of (?:al[- ])?jub(?:ai|ay)l\b", re.I)
UNSAFE = re.compile(r"\b(?:not|den(?:ies|ied|ial|y)|retract\w*|withdraw\w*|withdrew|false|hoax|debunk\w*|no (?:such )?incident|correction|corrected|update|another|second|two|several|multiple|tankers|"
                    r"tug\w*|missiles?|drones?|mines?|sunk|sank|sinking|collision|seized|previous|separate|"
                    r"unconfirmed|disputed|instead|yesterday|last week|no (?:strike|projectile|attack|tanker))\b", re.I)
STRIKE = re.compile(r"\btanker\b.{0,75}\b(?:(?:struck|hit) by (?:an? )?(?:unknown )?projectile|"
                    r"catches fire after projectile strike)\b", re.I)


def _detail(text):
    """One explicitly attributed account. Don't stitch facts across reports."""
    if UNSAFE.search(text) or not STRIKE.search(text) or not re.search(r"\bUKMTO\b", text, re.I):
        return None
    if TRANSIT.search(text) and not JUBAIL.search(text):
        return "Hormuz transit", ""
    jubail = JUBAIL.search(text)
    if jubail and "hormuz" not in text.lower() and re.search(r"\bfire\b", text, re.I):
        return "fire northeast of Jubail", jubail[1] or ""
    return None


def _notice_links(items, rows, now, assigned):
    from fetch_feeds import to_utc, reader_safe_title
    from maritime_incidents import locations

    def fresh(row):
        t = to_utc(row.get("publishedAt") or row.get("t"))
        return t if t and 0 <= (now - t).total_seconds() <= 86400 else None

    notices, reports = [], {}
    for row in items:
        key, title = row.get("eventKey"), row.get("title") or ""
        if not key:
            continue
        official = ATTACK_NOTICE.fullmatch(title)
        if (official and row.get("source") == "UKMTO" and row.get("label") == "official"
                and UKMTO_URL.fullmatch(row.get("url") or "")):
            text = row.get("summary") or ""
            detail = _detail(text)
            if (detail and (detail[0] == "Hormuz transit") == (official[1] == "Strait of Hormuz")
                    and not (locations(text) - ({"hormuz", "iran", "oman", "uae"} if TRANSIT.search(text) else {"saudi"}))):
                notices.append((key, row, detail, text))
        elif re.search(r"\b(?:tankers?|vessels?|ships?|tugs?)\b", title, re.I):
            reports.setdefault(key, []).append(row)
    if not notices:
        return []
    proposals = []
    for key, group in reports.items():
        lead = rows.get(key)
        if (not lead or lead not in group or not fresh(lead) or lead.get("label") in {"analysis", "official"}
                or not STRIKE.search(lead["title"]) or EXCLUDE.search(lead["title"])):
            continue
        texts = [r["title"] + " " + (r.get("summary") or "") for r in group]
        if any(UNSAFE.search(t) or NOTICE.search(t) or IMO.search(t) or VESSEL.search(t) for t in texts):
            continue
        combined = " ".join(texts)
        if len(set(filter(None, JUBAIL.findall(combined)))) > 1:
            continue
        for r, text in zip(group, texts):
            detail = _detail(text)
            stamp = fresh(r)
            if (not detail or not stamp or r.get("label") in {"analysis", "official"} or EXCLUDE.search(r["title"])
                    or not STRIKE.search(r["title"]) or not reader_safe_title(r["title"]) or not (r.get("url") or "").startswith("https://")):
                continue
            place, distance = detail
            scope = {"hormuz", "iran", "oman", "uae"} if place == "Hormuz transit" else {"saudi"}
            if any(locations(t) - scope for t in texts):
                continue
            # Check older notices too, before applying the publication window.
            candidates = [(other, notice) for other, notice, (site, miles), body in notices
                          if site == place and not (distance and miles and distance != miles)
                          and len(set(re.findall(r"\b(?:inbound|outbound)\b", (combined + " " + body).lower()))) < 2]
            if len(candidates) != 1:
                continue
            other, notice = candidates[0]
            issued = fresh(notice)
            if (not issued or rows.get(other) is not notice or abs((stamp - issued).total_seconds()) > 21600
                    or abs((fresh(lead) - issued).total_seconds()) > 21600):
                continue
            proposals.append(dict(keys=[key, other], kind="possible", ai=False,
                                  reason=f"UKMTO and press reports describe a tanker projectile strike · {place}"))
            break
    return [link for link in proposals if not assigned.intersection(link["keys"])
            and sum(other["keys"][1] == link["keys"][1] for other in proposals) == 1]


def link_incidents(items, events, now, cache=None):
    """Compare current leads and explicit UKMTO accounts. Never change identity or evidence."""
    ranked = {e["key"]: e.get("title") for e in events if e.get("key")}
    rows = {}
    for row in items:
        key = row.get("eventKey")
        if key and (key not in ranked or row.get("title") == ranked[key]):
            rows.setdefault(key, row)
    leads = [lead for row in rows.values() if (lead := _lead(row, now))]
    crashes = _mixed_crashes(leads)
    assigned = {k for group in crashes for k in group["keys"]}
    edges = _similarities(cache, now)
    # Require the same explanation across every pair, not just a path
    # through a third lead. Each key appears in at most one group.
    groups = []
    for candidate in leads:
        if candidate.key in assigned:
            continue
        for group, info in groups:
            if len(group) >= 5:
                continue
            links = [_pair(peer, candidate, edges) for peer in group]
            if not all(links) or len({link[:2] for link in links}) != 1:
                continue
            kind, reason, _ = links[0]
            if info and (info["kind"], info["reason"]) != (kind, reason):
                continue
            group.append(candidate)
            info.update(kind=kind, reason=reason, keys=[row.key for row in group],
                        ai=info.get("ai", False) or any(link[2] for link in links))
            break
        else:
            groups.append(([candidate], {}))
    links = crashes + [info for _, info in groups if info]
    assigned = {k for group in links for k in group["keys"]}
    return (links + _notice_links(items, rows, now, assigned))[:24]
