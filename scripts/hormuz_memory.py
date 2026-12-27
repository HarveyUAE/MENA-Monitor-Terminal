#!/usr/bin/env python3
"""Keep a sourced history of what actually changed around the Strait of Hormuz. Shadow mode: no page or prompt reads it.

The site republishes the same reports every 15 minutes, and data/facts.json is written over on every run, so nothing
records when a matter changed rather than was worded again. This does, without a model, from four inputs:
  - UKMTO notices (situation.json): new, revised or corrected;
  - the wire's developments (feed.json) on passage, attacks, military action, sanctions, talks and casualties;
  - the desk's facts for the theatre (facts.json): a new status or new figures, never a new wording;
  - weekly transits (portwatch.json).

data/hormuz-memory.json holds `records`, the latest state of each matter, and `history`, one entry per real change.
Entries are never edited. They are removed only when a report they cite is held, or when they are older than KEEP.
Levels: "material" changes the picture and rests on usable evidence; "detail" is new but minor, or not yet supported.
Repeats and rewordings are counted by day in `counts` and not listed.

scripts/hormuz_replay.py runs this over past snapshots and scores it against hand-picked developments.
"""
import argparse
import hashlib
import re
import sys
from datetime import timedelta
from pathlib import Path

import atomic_io
import facts
from ai_drafts import iso, load_json, now_utc, parse_time
from event_monitor import HORMUZ
from fetch_feeds import held_news_urls, mentions_held

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = "hormuz-memory.json"
VERSION = 1
KEEP = timedelta(days=90)
FORGET = timedelta(days=14)          # a matter not seen for this long leaves `records`; its history stays
SAME_STORY = timedelta(hours=72)
NOTICE_COVERS = timedelta(hours=12)  # a press report of an attack this close to an official notice is the same news
TRANSIT_MOVE = 0.25
COUNT_DAYS = 60

GULF_WATERS = re.compile(r"\b(?:Basra\w*|Al.?Faw|Shinas|Sohar|Khor Fakkan|Al Shamal|Nakilat|Kharg|naval blockade|blockade (?:of|on|against) Iran|"
                         r"Iran\w* (?:naval )?blockade|Gulf shipping|Iran\w*\b.*\btankers?|(?:Iraq|Kuwait|Qatar|Bahrain)\w*\b.*\b(?:oil|crude|LNG) exports?)\b", re.I)
ELSEWHERE = re.compile(r"\b(?:Gaza|Beirut|Hezbollah|Red Sea|Yemen\w*|Houthi\w*|Saudi port|Jeddah|Djibouti|Suez)\b", re.I)
ROLLING = re.compile(r"\b(?:live|latest|update for|residents|year in review|by the numbers|explained|analysis|opinion|how|why|what|oil prices?|oil (?:rises|climbs|steadies|extends)|brent|bourses|stocks)\b[: ]", re.I)
CORRECTION = re.compile(r"\b(?:was|were|is|are) not (?:struck|hit|attacked|involved)|\b(?:cancel|withdr[ae]w|rescind|retract)\w*|\bfalse alarm\b", re.I)
# Iran reports ships "hitting mines" several times a day, which other sources dispute. It is one standing claim.
MINE_CLAIM = re.compile(r"\b(?:mines?|violating|non.compliant|offending)\b|\b(?:Iran|IRGC)\b.*\btankers?\b.*\b(?:fire|ablaze|explo\w+)\b|"
                        r"\btankers? (?:explode|blast)", re.I)
TOPICS = (   # the first that matches names the matter
    ("sanctions", re.compile(r"\bsanction\w*", re.I)),
    ("casualties", re.compile(r"\b(?:casualt\w*|killed|dead|deaths?|missing|injur\w*)\b", re.I)),
    ("passage", re.compile(r"\b(?:halt\w*|suspend\w*|clos(?:e[ds]?|ure|ing)|reopen\w*|resum\w*|restor\w*|refus\w*|evacuat\w*|bars?|"
                           r"exports? (?:continue|grind|stop)\w*|record|divert\w*|rerout\w*)\b", re.I)),
    ("military", re.compile(r"\b(?:shoots?|shot|shooting) down|\bdown(?:s|ed|ing)\b|\bdestroy\w*|\bdisabl\w*|\bunmanned vessel", re.I)),
    ("talks", re.compile(r"\b(?:mechanism|agreement|truce|ceasefire|deal reached|clear progress|accus\w*|condemn\w*)\b", re.I)),
    ("rhetoric", re.compile(r"\b(?:warn\w*|threat\w*|vows?)\b", re.I)),
    ("evidence", re.compile(r"\b(?:not mines|lack evidence)\b", re.I)),
    ("attack", re.compile(r"\b(?:struck|hit|hits|attack\w*|target\w*|projectile\w*|strikes?)\b", re.I)),
)
WORSE = re.compile(r"\b(?:halt\w*|suspend\w*|clos\w+|stop\w*|grind\w*|refus\w*)\b", re.I)
BETTER = re.compile(r"\b(?:reopen\w*|resum\w*|restor\w*|continu\w*)\b", re.I)
PLACES = {"iraq": r"Iraq\w*|Basra\w*|Faw", "oman": r"Oman|Sohar|Shinas|Khasab", "uae": r"UAE|Emirat\w*|Fujairah|Khor Fakkan|Adnoc",
          "qatar": r"Qatar\w*|Nakilat|Al Shamal", "kuwait": r"Kuwait\w*", "hormuz": r"Hormuz"}
PLACES = {name: re.compile(rf"\b(?:{words})\b", re.I) for name, words in PLACES.items()}
STOP = set("a an and as at after by for from in into is its it of off on or over says said say near the to with was were us iran".split())
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
FIGURE = re.compile(r"\d[\d,.]*\d|\d")


def words(text):
    return {re.sub(r"(?:ed|es|s)$", "", w) for w in re.findall(r"[a-z0-9]+", str(text).lower()) if w not in STOP and len(w) > 2}


def alike(a, b):
    a, b = words(a), words(b)
    return len(a & b) / len(a | b) if a and b else 0.0


def figures(text):
    return sorted({f.replace(",", "") for f in FIGURE.findall(str(text))})


def link_key(url):
    """One UKMTO notice is linked in two ways."""
    found = UUID.search(str(url)) if "ukmto" in str(url) else None
    return found.group(0).lower() if found else str(url)


def ref(title, url, publisher, at):
    return {"title": title, "url": url, "publisher": publisher, "publishedAt": at}


class Memory:
    def __init__(self, store, now):
        fresh = not isinstance(store, dict) or store.get("version") != VERSION
        self.first = fresh      # the first run records where things stand, not that they changed
        self.records = {} if fresh else dict(store.get("records") or {})
        self.history = [] if fresh else list(store.get("history") or [])
        self.counts = {} if fresh else dict(store.get("counts") or {})
        self.inputs = {} if fresh else dict(store.get("inputs") or {})
        self.now, self.today = now, iso(now)[:10]

    def count(self, what):
        day = self.counts.setdefault(self.today, {})
        day[what] = day.get(what, 0) + 1

    def log(self, key, level, change, text, refs, before="", **extra):
        if self.first:
            return
        if key.startswith("wire:") and any(h["text"] == text and (h["level"] == "material" or level == "detail")
               and self.now - parse_time(h["at"]) <= SAME_STORY for h in self.history):
            self.count("unchanged")     # two clusters can carry one headline
            return
        self.count(level)
        number = hashlib.sha256(f"{key}|{change}|{text}|{iso(self.now)}".encode()).hexdigest()[:10]
        self.history.append({"id": number, "at": iso(self.now), "record": key, "level": level, "change": change, "text": text,
                             **({"before": before} if before else {}), "refs": refs, **extra})

    def put(self, key, **state):
        old = self.records.get(key, {})
        self.records[key] = {"firstSeen": old.get("firstSeen", iso(self.now)), **state, "lastSeen": iso(self.now)}

    def lane(self, prefix):
        return {k: r for k, r in self.records.items() if k.startswith(prefix)}


# ---------- the four inputs ----------

def notices(memory, situation):
    for event in situation.get("events") or []:
        if event.get("scope") != "hormuz":
            continue
        for row in event.get("reports") or []:
            if row.get("source") != "ukmto" or not row.get("recordId"):
                continue
            number = re.search(r"#(\d+)", row["title"])
            key = "notice:" + (number.group(1) if number else row["recordId"])
            text, title = row.get("excerpt") or "", row["title"]
            old = memory.records.get(key)
            stamp = row.get("publishedAt") or ""
            if old and stamp < old["reportedAt"]:
                continue    # an earlier version of the same notice, still in the window
            refs = [ref(title, row["url"], "UKMTO", stamp)]
            if not old:
                memory.log(key, "material" if "Attack" in title else "detail", "new notice", f"{title}: {text}", refs)
            elif (old["title"], old["text"]) == (title, text):
                memory.count("unchanged")
            elif CORRECTION.search(text) and not CORRECTION.search(old["text"]):
                memory.log(key, "material", "corrected", f"{title}: {text}", refs, before=old["text"])
            else:
                memory.log(key, "detail", "revised", f"{title}: {text}", refs, before=old["text"])
            memory.put(key, kind="notice", title=title, text=text, reportedAt=stamp, refs=refs,
                       corrected=bool(CORRECTION.search(text)))


def topic_of(title):
    if ROLLING.search(title) or ELSEWHERE.search(title) or not (HORMUZ.search(title) or GULF_WATERS.search(title)):
        return None
    if MINE_CLAIM.search(title) and not re.search(r"not mines|lack evidence", title, re.I):
        return "mine-claim"
    return next((name for name, pattern in TOPICS if pattern.search(title)), None)


def usable(event):
    """An official record, two independent newsrooms, or one outlet graded B or better. State media alone is a claim."""
    evidence = event.get("evidence") or {}
    if evidence.get("partisanOnly") or evidence.get("status") == "disputed" or evidence.get("withheld"):
        return False
    return bool(evidence.get("official") or (evidence.get("independentCount") or 0) >= 2
                or any(grade[:1] in "AB" for grade in event.get("grades") or {}))


def wire(memory, feed):
    links = {row.get("eventKey"): row for row in feed.get("items") or [] if row.get("eventKey")}
    for event in feed.get("events") or []:
        title = event.get("title") or ""
        if ROLLING.search(title):   # a live page leads the cluster: take the first report in it that names one matter
            title = next((t["title"] for t in event.get("timeline") or [] if topic_of(t.get("title") or "")), title)
        topic = topic_of(title)
        if not topic or title.startswith("UKMTO #"):
            continue
        last = event.get("last") or ""
        lead = next((t for t in event.get("timeline") or [] if t.get("title") == title), None) or links.get(event["key"]) or {}
        refs = [ref(title, lead.get("url") or (event.get("items") or [""])[0], lead.get("source") or (event.get("sources") or [""])[0],
                    lead.get("t") or last)]
        if topic == "mine-claim":
            if "wire:mine-claim" not in memory.records:
                memory.log("wire:mine-claim", "detail", "standing claim", title, refs)
            else:
                memory.count("repeated claim")
            memory.put("wire:mine-claim", kind="claim", topic=topic, title=title, reportedAt=last, supported=False, refs=refs)
            continue
        names = [event.get("eventId") or event["key"], event["key"], *(event.get("aliases") or [])]
        lane = memory.lane("wire:")
        when = parse_time(event.get("first") or last)
        # By wording first: a cluster can move on to a matter that another record already holds.
        key = next((k for k, r in lane.items() if r.get("topic") == topic and alike(r["title"], title) >= .5
                    and when and abs(when - parse_time(r["reportedAt"])) <= SAME_STORY), None) \
            or next((k for n in names if (k := f"wire:{n}") in lane), None)
        old, supported = lane.get(key) if key else None, usable(event)
        key = key or f"wire:{names[0]}"
        if old and old.get("topic") == topic or old and alike(old["title"], title) >= .5:
            if supported and not old["supported"]:
                memory.log(key, level(memory, topic, title, last, True), "now supported", title, refs)
            else:
                memory.count("unchanged" if old["title"] == title else "reworded")
            supported = supported or old["supported"]
            topic = old["topic"]
        else:           # new, or the cluster has moved on to another matter
            memory.log(key, level(memory, topic, title, last, supported), "new report" if not old else "new development", title, refs,
                       before=old["title"] if old else "", supported=supported, **against(memory, key, topic, title, last))
        memory.put(key, kind="report", topic=topic, title=title, reportedAt=last, supported=supported, refs=refs,
                   places=[n for n, p in PLACES.items() if p.search(title)])


def level(memory, topic, title, when, supported):
    if not supported or topic == "rhetoric":
        return "detail"
    if topic != "attack":
        return "material"
    at, here = parse_time(when), {n for n, p in PLACES.items() if p.search(title)} - {"hormuz"}
    # A title that names no country may be about any of the notices, so a notice at that time covers it.
    covered = any(at and parse_time(r["reportedAt"]) and abs(at - parse_time(r["reportedAt"])) <= NOTICE_COVERS
                  and (not here or any(PLACES[n].search(r["title"] + " " + r["text"]) for n in here))
                  for r in memory.lane("notice:").values())
    return "detail" if covered else "material"


def against(memory, key, topic, title, when):
    """A report that passage or exports stopped, set against one that they go on, in the same place."""
    way = "worse" if WORSE.search(title) else "better" if BETTER.search(title) else ""
    if topic != "passage" or not way:
        return {}
    here, opposite, at = {n for n, p in PLACES.items() if p.search(title)}, BETTER if way == "worse" else WORSE, parse_time(when)
    clash = [k for k, r in memory.lane("wire:").items() if k != key and r.get("topic") == "passage" and here & set(r.get("places") or [])
             and opposite.search(r["title"]) and at and abs(at - parse_time(r["reportedAt"])) <= SAME_STORY]
    return {"contradicts": clash} if clash else {}


def desk_facts(memory, store):
    known = {link_key(r["url"]) for k, rec in memory.records.items() if not k.startswith("fact:") for r in rec.get("refs") or []}
    for fact in store.get("facts") or []:
        if fact.get("theatre") != "hormuz":
            continue
        key, text, status, newest = "fact:" + fact["id"], fact["now"], fact["status"], fact["changedAt"]
        refs = [ref(r["title"], r["url"], r["publisher"], r["publishedAt"]) for r in fact.get("refs") or []]
        old = memory.records.get(key)
        if not old:
            covered = any(link_key(r["url"]) in known for r in refs)
            memory.log(key, "material" if fact.get("firm") and status in ("confirmed", "corrected") and not covered else "detail",
                       "new fact", text, refs, status=status)
        elif old["status"] != status:
            # The model may re-judge the same reports. Only a newer report makes that a change in the world.
            moved = newest > old["reportedAt"]
            memory.log(key, "material" if moved else "detail", f"{old['status']} to {status}" + ("" if moved else ", same reports"),
                       text, refs, before=old["title"], status=status)
        elif newest > old["reportedAt"] and set(figures(text)) - set(old["figures"]):
            memory.log(key, "detail", "new figures", text, refs, before=old["title"], status=status)
        else:
            memory.count("unchanged" if old["title"] == text else "reworded")
        memory.put(key, kind="fact", title=text, status=status, reportedAt=newest, figures=figures(text), refs=refs)


def transits(memory, ports):
    row = next((r for r in ports.get("rows") or [] if "Hormuz" in str(r.get("name"))), None)
    if not ports.get("ok") or not row or not ports.get("through") or not isinstance(row.get("current"), (int, float)):
        return
    key, now, through = "transits", row["current"], ports["through"]
    refs = [ref("IMF PortWatch, Strait of Hormuz", "https://portwatch.imf.org/", "IMF PortWatch", through)]
    old = memory.records.get(key)
    if old and through > old["reportedAt"]:
        moved = abs(now - old["value"]) >= TRANSIT_MOVE * max(old["value"], 1)
        memory.log(key, "material" if moved else "detail", "weekly transits",
                   f"Transits {now} for the week to {through}, from {old['value']}", refs)
    elif old:
        memory.count("unchanged")
    if not old or through >= old["reportedAt"]:
        memory.put(key, kind="transits", title=f"Transits {now} for the week to {through}", value=now, reportedAt=through, refs=refs)


# ---------- the run ----------

def update(store, situation, feed, fact_store, ports, now, holds=frozenset()):
    """The next store. Pure: no files and no model. An input that is missing leaves what is known about it alone."""
    memory = Memory(store, now)
    for name, read, source in (("notices", notices, situation), ("wire", wire, feed), ("facts", desk_facts, fact_store),
                               ("transits", transits, ports)):
        if isinstance(source, dict) and source:
            read(memory, source)
            memory.inputs[name] = iso(now)
    fresh = {k: r for k, r in memory.records.items() if parse_time(r["lastSeen"]) and now - parse_time(r["lastSeen"]) <= FORGET}
    history = [h for h in memory.history if now - parse_time(h["at"]) <= KEEP]
    if holds:
        fresh = {k: r for k, r in fresh.items() if not mentions_held(r, holds)}
        history = [h for h in history if not mentions_held(h, holds)]
    return {"version": VERSION, "mode": "shadow", "updatedAt": iso(now), "inputs": memory.inputs, "records": fresh, "history": history,
            "counts": dict(sorted(memory.counts.items())[-COUNT_DAYS:])}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", default=str(ROOT / "data"))
    data, now = Path(parser.parse_args().data), now_utc()
    path = data / OUTPUT
    if path.exists() and load_json(path, None) is None:
        raise SystemExit("The Hormuz memory cannot be read. It is left as it is, so that its history is not lost.")
    before = load_json(path, {})
    after = update(before, load_json(data / "situation.json", {}), load_json(data / "feed.json", {}), facts.load(data, now),
                   load_json(data / "portwatch.json", {}), now, held_news_urls())
    atomic_io.write_json(path, after, separators=(",", ":"))
    seen = {h["id"] for h in before.get("history") or []}
    for entry in (h for h in after["history"] if h["id"] not in seen):
        print(f"  {entry['level']}: {entry['change']}: {entry['text'][:140]}")
    print(f"Hormuz memory: {len(after['records'])} matters, {len(after['history'])} changes on record")


if __name__ == "__main__":
    sys.exit(main())
