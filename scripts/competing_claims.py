"""Pair opposing *reports*, never infer which account is correct.

Full-title templates keep the denial attached to the event itself. A claim
about who was responsible or the absence of confirmation is a different issue.
"""
import re
from collections import defaultdict
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from digest_quality import family
from news_index import direct_official, newsroom_eligible


# Require a named facility or locality and a matching national authority.
SITES = (
    ("jurf", "iraq", r"jurf al[- ]sakh(?:a)?r"),
    ("ain-al-asad", "iraq", r"(?:ain|ayn) al[- ]asad air ?base"),
    ("erbil", "iraq", r"erbil international airport"),
    ("al-udeid", "qatar", r"al[- ]udeid air ?base"),
    ("beirut", "lebanon", r"beirut international airport"),
)
STRIKE = r"(?:an? )?air[- ]?strike"
INTERCEPTION = re.compile(
    r"(saudi arabia|saudi-led coalition|uae|kuwait|bahrain|qatar|jordan|israel) "
    r"(intercepts?|intercepted|shot down|shoots down|failed to intercept|failed to shoot down) "
    r"([1-9]|one|two|three|four|five|six|seven|eight|nine) (houthi|iranian|hezbollah) (drones?|missiles?)")
EXPORT = re.compile(
    r"(iraq|iran|libya|saudi arabia|kuwait|oman|qatar|uae) "
    r"(halts|halted|suspends|suspended|denies halting|denies suspending|denies reports of a halt to) "
    r"(?:its )?(oil|crude oil|gas|lng) exports(?: (?:via|through|from) (turkey|ceyhan|basra|hormuz))?")
CLOSURE = re.compile(
    r"(iran|egypt|iraq|kuwait|lebanon|israel) "
    r"(closes|closed|shuts|denies closing|denies shutting|denies reports of closure of) "
    r"(?:the )?(strait of hormuz|suez canal|beirut airport|baghdad airport|kuwait airport|ben gurion airport)")
MINE = re.compile(
    r"ukmto #(\d{1,4})\s*[:·-]\s*(?:oil )?tanker hit by "
    r"((?:a )?(?:naval |sea )?mine|(?:a )?(?:missile|drone|strike), not (?:a )?(?:naval |sea )?mine)")


def classify(title):
    """Return an incident key, challenge flag, maximum span and scope."""
    text = " ".join(title.lower().replace("’", "'").strip(" .").split())
    if re.search(r"air[- ]?strike", text):
        for code, authority, place in SITES:
            site = rf"(?:{authority}'s )?{place}"
            if re.fullmatch(rf"(?:death toll rises to (?:\d+|three) in )?{STRIKE} (?:on|in|at) {site}(?: kills (?:[1-9]|three))?", text):
                return ("strike", code), False, 18, "Reported airstrike"
            denial = rf"{authority} (?:finds no evidence of|rules out) "
            if re.fullmatch(denial + rf"(?:{site} air[- ]?strike|{STRIKE} (?:on|in|at) {site})", text):
                return ("strike", code), True, 18, "Reported airstrike"
    if m := INTERCEPTION.fullmatch(text):
        actor, action, count, origin, target = m.groups()
        if not count.isdigit():
            count = str("zero one two three four five six seven eight nine".split().index(count))
        return ("intercept", actor, count, origin, target.rstrip("s")), action.startswith("failed"), 3, "Interception"
    if m := EXPORT.fullmatch(text):
        actor, action, commodity, route = m.groups()
        return ("exports", actor, commodity, route), action.startswith("denies"), 8, "Export halt"
    if m := CLOSURE.fullmatch(re.sub(r"(?<=hormuz) (?:to shipping|amid tensions)$", "", text)):
        actor, action, site = m.groups()
        return ("closure", actor, site), action.startswith("denies"), 8, "Closure"
    # Unnamed vessels and even identical vessel counts often refer to different
    # incidents. Require an incident identifier, not just the same strait.
    if m := MINE.fullmatch(text):
        return ("mine", m[1]), "not " in m[2], 24, "Cause of tanker damage"


def identity(row):
    """Recheck an existing challenge without relying on the collector clock."""
    url = row.get("url") or ""
    if (not url.startswith("https://")
            or row.get("digestEligible") is False or not family(row)
            or not re.fullmatch(r"[ABC][123]", row.get("grade") or "")
            or not (newsroom_eligible(row) or direct_official(row))):
        return None
    try:
        link = urlsplit(url)
        if not link.hostname or link.username is not None:
            return None
    except ValueError:
        return None
    match = classify(row.get("title") or "")
    if match:
        key, challenge, _, scope = match
        return key, challenge, scope
    return None


def pairs(rows):
    groups = defaultdict(list)
    seen = set()
    duplicates = set()
    for row in rows:
        url = row.get("url") or ""
        if url in seen:
            duplicates.add(url)
            continue
        seen.add(url)
        stamp = row.get("_ts")
        if not isinstance(stamp, datetime) or not stamp.tzinfo:
            continue
        if match := identity(row):
            key, challenge, scope = match
            groups[key].append((row, challenge, scope))

    result = {}
    for group in groups.values():
        yes = [r for r, challenge, _ in group if not challenge]
        no = [r for r, challenge, _ in group if challenge]
        if not yes or not no or any(r["url"] in duplicates for r, _, _ in group):
            continue
        _, _, hours, scope = classify(yes[0]["title"])
        stamps = [r["_ts"] for r, _, _ in group]
        # Multiple publications can carry one claim. Do not guess among
        # repeated episodes spread beyond the template's narrow time window.
        if max(stamps) - min(stamps) > timedelta(hours=hours):
            continue
        for row, challenge, _ in group:
            opposite = yes if challenge else no
            candidates = [peer for peer in opposite if family(row).casefold() != family(peer).casefold()
                          and (peer["_ts"] <= row["_ts"] if challenge else row["_ts"] <= peer["_ts"])
                          and row["url"].split("#")[0] != peer["url"].split("#")[0]]
            if candidates:
                peer = min(candidates, key=lambda x: (x["_ts"], x["url"]))
                a, b = (peer, row) if challenge else (row, peer)
                result[row["url"]] = dict(scope=scope, claim=a["url"], challenge=b["url"])
    return result
