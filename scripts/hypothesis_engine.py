"""Read-only evidence assessment. Publishes only the standalone research ledger."""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import theatre_research as research
from atomic_io import write_json
from hypothesis_rules import RULES, EDGES

DATA = Path(__file__).resolve().parents[1] / "data"
VERSION = 1
WINDOW = timedelta(hours=72)
DOUBT = re.compile(r"\b(?:unlikely|inaccurate|last year|last month|previously|debunks?|misleading|refutes?|untrue|not|no|never|denies|deny|denied|rejects|rumou?r|reportedly|could|might|would|may|can|will|if|unless|pending|plans?|considers?|expected|proposes?|warns?|unconfirmed|false|alleged|claims?|seeks?|fears?|urges?|threatens?|aims?|predicts?|possible|prepares?|mulling|avoids?|disputes?|amid reports|yet to)\b|[?]|n['’]t\b", re.I)
ID = re.compile(r"[A-Za-z0-9_-]{1,40}")


def stamp(value):
    at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if at.tzinfo is None:
        raise ValueError("timezone required")
    return at.astimezone(timezone.utc)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:20]


def match(pattern, text):
    return bool(re.search(r"\b(?:" + pattern + r")\b", text, re.I))


def registry():
    rules = {}
    for line in RULES.strip().splitlines():
        key, statement, region, positive, negative, test = line.split(";")
        if key in rules:
            raise ValueError("duplicate question")
        rules[key] = dict(id=key, theatre=key.split(".")[0], statement=statement, context=region,
                          positive=positive, negative=negative, test=test, version=digest(line))
    return rules


def binding(e):
    # Non-security checksum for same-clock editorial changes in the browser.
    n = 2166136261
    for char in e["title"]:
        n = ((n ^ ord(char)) * 16777619) & 0xffffffff
    return n


def candidate(e, at):
    """Evaluate event eligibility independently of which proposition it could support."""
    ev = e.get("evidence") or {}
    if (not ID.fullmatch(e.get("eventId") or "") or not e.get("materialRevision")
            or e.get("digestEligible") is not True or e.get("offTheatre") or e.get("contested")
            or ev.get("status") != "confirmed" or not ev.get("contestChecked") or not ev.get("provenance")
            or any(ev.get(k) for k in ("speaker","contest","amendment","partisanOnly","unverifiedFigures"))):
        return False
    if not (ev.get("official") and any(re.match(r"https://[a-z0-9.-]+/", r.get("url",""), re.I)
                                      for r in e.get("primaryRecords",[]))):
        n = ev.get("independentCount")
        if type(n) is not int or n < 2 or len({v.strip().casefold() for v in ev.get("confirmers", []) if isinstance(v,str) and v.strip()}) < 2:
            return False
    try:
        times = [stamp(e[k]) for k in ("first","firstSeenAt","last","newFactAt")]
    except (AttributeError, KeyError, ValueError, TypeError):
        return False
    title = e.get("title") or ""
    return (bool(title.strip()) and max(times) <= at and times[0] <= times[3] <= times[2]
            and at-times[3] <= WINDOW and not DOUBT.search(title)
            and not re.search(r"\b(?:south sudan|caribbean|cuba|somali basin)\b", title, re.I))


def claims(events, at):
    # Suppress the whole alias family on contradictory revisions. Never count copies twice.
    rows = []
    for event in events:
        key = event.get("eventId")
        if not key:
            continue
        ids = set([key, event.get("key")] + (event.get("aliases") or [])) - {None, ""}
        tokens = {"id:"+i for i in ids}
        tokens.update("record:"+r["url"] for r in event.get("primaryRecords", []) if r.get("url"))
        tokens.add("text:"+re.sub(r"\W+", " ", event["title"].casefold()).strip())
        group = [event]
        for old, members in rows[:]:
            if old & tokens:
                rows.remove((old, members))
                tokens.update(old)
                group.extend(members)
        rows.append((tokens, group))
    out = []
    for tokens, group in rows:
        if not all(candidate(e, at) for e in group):
            continue
        if len({(e["title"],e["materialRevision"],e["theatre"]) for e in group}) != 1:
            continue
        out.append(min(group, key=lambda e:e["eventId"]))
    return sorted(out, key=lambda e:(e["newFactAt"],e["eventId"]), reverse=True)


def direction(rule, event):
    title = event["title"]
    if event["theatre"] != rule["theatre"] or not match(rule["context"], title):
        return 0
    if rule["id"] in ("gulf.diplomacy","turkey.mediation") and not match("mediation|mediated|brokered",title):
        return 0
    if rule["id"] == "gulf.activity" and not match("shipping|freight|hormuz",title):
        return 0
    return int(match(rule["positive"], title)) - int(match(rule["negative"], title))


def evaluate(rule, rows, previous, at):
    plus, minus = [], []
    for e in rows:
        sign = direction(rule,e)
        if sign:
            (plus if sign > 0 else minus).append(e["eventId"])
    status = ("Mixed evidence" if plus and minus else "Supporting evidence" if plus else
              "Contrary evidence" if minus else "No qualifying evidence")
    revision = digest(sorted((e["eventId"], e["materialRevision"], e["eventId"] in plus)
                             for e in rows if e["eventId"] in plus + minus))
    same = previous.get("version") == rule["version"]
    history = previous.get("history", [])[:] if same else []
    if not same or revision != previous.get("revision"):
        why = ("Initial review" if not previous else "Criteria changed" if not same else
               "Evidence left the active sample" if not plus and not minus else "Evidence changed")
        history.append(dict(at=at.isoformat(), state=status, why=why, forCount=len(plus),
                            againstCount=len(minus), revision=revision))
    return dict(id=rule["id"], version=rule["version"], statement=rule["statement"], test=rule["test"],
                state=status, supporting=plus, contrary=minus, revision=revision, history=history[-30:])


def build(feed, old, now, live=False):
    if feed.get("curatedOnly") or feed.get("heldTitleKeys") or feed.get("moderationRevision"):
        return dict(version=VERSION, paused=True, reason="Editorial hold")
    at = stamp(feed["updated"])
    coverage = feed.get("coverage") or {}
    if (not timedelta() <= now-at <= timedelta(hours=3) or coverage.get("servedStale") or
            coverage.get("state") not in ("fresh","partial") or not feed.get("events")):
        raise ValueError("stale, empty or future feed")
    if old.get("updated") and stamp(old["updated"]) > at:
        raise ValueError("feed regressed")
    rules = registry()
    previous = {c["id"]:c for p in old.get("profiles",{}).values() for c in p["cases"]}
    rows = claims(feed["events"],at)
    profiles = {}
    for rule in rules.values():
        p = profiles.setdefault(rule["theatre"],dict(cases=[],links=[]))
        p["cases"].append(evaluate(rule,rows,previous.get(rule["id"],{}),at))
    tracked = {k for p in profiles.values() for c in p["cases"] for k in c["supporting"]+c["contrary"]}
    # New candidate questions remain outside the active rule set until the criteria are reviewed.
    for theatre,p in profiles.items():
        free = [e for e in rows if e["theatre"] == theatre and e["eventId"] not in tracked
                and match("ceasefire|sanctions|tanker|blockade|embargo|missile|diplomacy|truce|negotiations|displacement|aid convoy", e["title"])
                and e.get("severity",0) >= 3 and any(match(r["context"],e["title"])
                    for r in rules.values() if r["theatre"]==theatre)]
        if free:
            p["candidate"] = free[0]["eventId"]
            tracked.add(p["candidate"])
    for a,b,label,left,right in EDGES:
        pair = [[e["eventId"] for e in rows if e["theatre"] == region and match(pattern,e["title"])][:2]
                for region,pattern in ((a,left),(b,right))]
        for src,dest in ((a,b),(b,a)):
            profiles[src]["links"].append(dict(to=dest,label=label,here=pair[int(src==b)],there=pair[int(src==a)]))
        tracked.update(pair[0]+pair[1])
    enriched = [dict(e,_ref=dict(revision=e["materialRevision"], theatre=e["theatre"], titleKey=binding(e),
                evidenceRevision=e.get("evidenceRevision"), at=e["newFactAt"],
                basis="Official record" if e["evidence"].get("official") else "Multiple newsrooms")) for e in rows]
    refs = {e["eventId"]:e["_ref"] for e in enriched if e["eventId"] in tracked}
    # No copied article text or arbitrary URLs in this ledger.
    today = (at + timedelta(hours=4)).date().isoformat()
    daily = [r for r in old.get("days",[]) if r["date"] < today][-6:]
    cases = [c for p in profiles.values() for c in p["cases"]]
    daily.append(dict(date=today, eligible=len(rows), reviewed=len(feed["events"]),
                      active=sum(bool(c["supporting"]+c["contrary"]) for c in cases),
                      mixed=sum(bool(c["supporting"] and c["contrary"]) for c in cases)))
    result = dict(version=VERSION,updated=feed["updated"],partial=bool(coverage["state"]=="partial" or
                coverage.get("providerDegraded") or coverage.get("partialSources")),
                profiles=profiles, refs=refs, days=daily)
    research.track(result,old,feed,enriched)
    models = research.configured() if live and research.due(result,old) else None
    research.panel(result,old,enriched,models)
    return result


def run():
    from fetch_feeds import held_news_urls
    path = DATA/"hypotheses.json"
    feed = json.loads((DATA/"feed.json").read_text(encoding="utf8"))
    if held_news_urls():
        feed["curatedOnly"] = True
    old = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    result = build(feed,old,datetime.now(timezone.utc),live=True)
    if not result.get("paused"):
        expected = {x["id"] for x in json.loads((DATA/"taxonomy.json").read_text())["theatres"]}
        if expected != set(result["profiles"]):
            raise ValueError("incomplete theatre coverage")
    write_json(path,result,separators=(",",":"))
    print("Research ledger",result.get("days",[{"paused":True}])[-1])


if __name__=="__main__":
    run()
