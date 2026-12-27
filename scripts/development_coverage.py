"""Compare an independent publisher sample with the editions actually produced.

The unit is a reference headline, never a count of unique incidents. A candidate
is a search aid only. Nothing here feeds the ranker or asserts corroboration.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

import claims
import fetch_feeds as wire
import notice_coverage
from news_index import stated_counts
from news_evidence import alignment_terms

ROOT = Path(__file__).resolve().parents[1]
# Direct feeds outside the scheduled wire catalog. The same publication may
# still arrive through syndication or Google, which is counted separately.
PANEL = {
    "Middle East Monitor": "https://www.middleeastmonitor.com/feed/",
    "DW": "https://rss.dw.com/rdf/rss-en-world",
    "Dawn": "https://www.dawn.com/feeds/world",
    "The Hindu": "https://www.thehindu.com/news/international/feeder/default.rss",
    "Egyptian Streets": "https://egyptianstreets.com/feed/",
    "Tehran Times": "https://www.tehrantimes.com/rss",
    "Times of Israel": "https://www.timesofisrael.com/feed/",
}
# Controls are a separate denominator. They test loss inside the production
# pipeline, never coverage of events outside our existing sources.
CONTROLS = {name: url for name, url, *_ in wire.FEEDS
            if name in {"Sudan Tribune", "Al Jazeera English", "BBC News", "The Guardian", "Al-Monitor"}}
WINDOW = timedelta(hours=18)
GRACE = timedelta(minutes=45)
MAX_GAP = timedelta(minutes=45)
# Later publishers often recap a development already on the wire overnight.
PRIOR = timedelta(hours=18)
# Deliberately independent of the collector's country, severity and digest gates.
REGION = re.compile(
    r"\b(?:Iran\w*|Iraq\w*|Tehran|Baghdad|Israel\w*|Tel Aviv|Palestin\w*|West Bank|Gaza|Leban\w*|Beirut|"
    r"Syria\w*|Damascus|Jordan\w*|Egypt\w*|Cairo|Sudan\w*|Darfur|Libya\w*|Tunisi\w*|Algeri\w*|Morocc\w*|"
    r"Yemen\w*|Saudi\w*|Riyadh|Jeddah|UAE|Emirati\w*|Abu Dhabi|Dubai|Qatar\w*|Doha|Bahrain\w*|Kuwait\w*|"
    r"Oman\w*|Muscat|Turkey|Türkiye|Turkish|Ankara|Hormuz|Red Sea|Suez|Houthis?|RSF|Hezbollah|Hamas|OPEC)\b", re.I)
SIGNALS = {
    "civilian": r"displac\w+|flee\w*|famine|evacuat\w+|hospital\w*|humanitarian|refugees?",
    "transport": r"tankers?|cargo ships?|vessels?|airspace|ports?|airports?|shipping|strait|pipeline\w*",
    "economy": r"sanctions?|tariffs?|interest rates?|rate (?:cut|hike)|default\w*|devalu\w*|oil exports?|oil output|OPEC",
    "politics": r"ceasefire|truce|coup|resigns?|elections?|parliament dissolv\w*|martial law|state of emergency",
    "security": r"airstrikes?|strikes?|missiles?|drones?|attack\w*|kills?|killed|dead|clashes|bomb\w*|injured|nuclear",
}
PATTERNS = {k: re.compile(r"\b(?:" + v + r")\b", re.I) for k, v in SIGNALS.items()}
GENERIC = set("reported reports after against over military forces army says said more latest updates news live today".split())


def stamp(raw):
    try:
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            dt = parsedate_to_datetime(raw)
        return dt.astimezone(timezone.utc) if dt and dt.tzinfo else None
    except (TypeError, ValueError, OverflowError, IndexError, AttributeError):
        return None


def capture(url):
    try:
        return wire.parse(wire.fetch_bytes(url, headers={"User-Agent": wire.UA}, timeout=12))
    except Exception:
        # Never emit arbitrary response or exception text in a workflow command.
        return None


def references(panel, now, catalog=PANEL):
    health, refs = {}, []
    for publisher, url in catalog.items():
        rows = panel.get(publisher)
        if catalog is PANEL and any(f[1] == url for f in wire.FEEDS):
            health[publisher] = "in-collector"
            continue
        if not rows:
            health[publisher] = "empty" if rows == [] else "unavailable"
            continue
        seen = set()
        recent = False
        for row in rows:
            at = stamp(row.get("date"))
            if not at or not now - WINDOW <= at <= now:
                continue
            link = wire.canonical_url(row.get("link"))
            title = wire.clean(row.get("title"), 300)
            expected = {"DW": "www.dw.com", "BBC News": "www.bbc.com"}.get(publisher, urlsplit(url).hostname)
            hosts = {expected, "www.bbc.co.uk"} if publisher == "BBC News" else {expected}
            if not title or not link or urlsplit(link).hostname not in hosts:
                continue
            recent = True
            topic = next((key for key, pattern in PATTERNS.items() if pattern.search(title)), None)
            identity = title.casefold()
            if not topic or not REGION.search(title) or link in seen or identity in seen:
                continue
            seen.update((link, identity))
            refs.append(dict(publisher=publisher, title=title, link=link, at=at, topic=topic))
        health[publisher] = "ok" if recent else "no-recent-valid-entries"
    return health, refs


def history():
    """Read the paired snapshots committed by the publisher, including evicted articles."""
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL)
    commits = git("log", "-125", "--format=%H", "--", "data/feed.json").decode().splitlines()
    for sha in commits:
        try:
            feed = json.loads(git("show", sha + ":data/feed.json"))
        except (subprocess.CalledProcessError, ValueError):
            continue
        try:
            top = json.loads(git("show", sha + ":data/top.json"))
        except (subprocess.CalledProcessError, ValueError):
            top = {}
        yield feed, top


def index(editions, now):
    # First appearance in a *fresh edition* of this exact headline. firstSeenAt
    # follows URLs through edits, so using that field here would backdate news.
    observed, clocks, monitored = {}, set(), {}
    control_keys = {wire.feed_key((name, url)): name for name, url in CONTROLS.items()}
    for feed, top in editions:
        at = stamp(feed.get("lastSuccessfulCheck"))
        quality = feed.get("coverage") or {}
        if (not at or not now - WINDOW - PRIOR - MAX_GAP <= at <= now or not feed.get("items")
                or quality.get("state") != "fresh" or quality.get("servedStale") or quality.get("providerDegraded")
                or feed.get("curatedOnly") or feed.get("heldTitleKeys") or feed.get("moderationRevision")):
            continue
        clocks.add(at)
        for key, publisher in control_keys.items():
            health = feed.get("health", {}).get(key)
            if health and health.get("name") == publisher:
                monitored.setdefault(publisher, []).append((at, health.get("status")))
        ranked = {e["key"]: e for e in feed.get("events", []) if e.get("key")}
        above = ({(r.get("id"), r.get("title")) for r in top.get("rows", [])}
                 if isinstance(top.get("rows"), list) and stamp(top.get("lastSuccessfulCheck")) == at else None)
        for row in feed["items"]:
            url, title = wire.canonical_url(row.get("url")), row.get("title")
            published = stamp(row.get("t"))
            if not title or not url or not published or published > at:
                continue
            key = (url, title)
            if key not in observed:
                observed[key] = dict(url=url, title=title, terms=alignment_terms(title) - GENERIC,
                                     published=published, first=at, stages={})
            item = observed[key]
            if at < item["first"]:
                item.update(first=at, published=published)
            event = ranked.get(row.get("eventKey"))
            if not event or row.get("claimRole") or event.get("title") != title or not notice_coverage.member(event, row):
                continue
            eid = event.get("eventId") or event["key"]
            stages = item["stages"]
            stages["ranked"] = min(at, stages.get("ranked", at))
            if above is not None:
                stages["checkedTop"] = True
                if (eid, title) in above:
                    stages["top"] = min(at, stages.get("top", at))
    return sorted(clocks), list(observed.values()), monitored


def match(ref, rows, control=False):
    """Only the same URL and headline, or identical wording, earns an exact match."""
    title = ref["title"]
    wanted = alignment_terms(title) - GENERIC
    counts = stated_counts(title)
    best = None
    for row in rows:
        if row["published"] < ref["at"] - PRIOR:
            continue
        exact = title.casefold() == row["title"].casefold()
        if control and ref["link"] != row["url"]:
            continue
        if control and not exact:
            kind, score = "changed-title", 1
        elif exact:
            kind, score = ("same-report", 3) if ref["link"] == row["url"] else ("same-headline", 2)
        else:
            common = wanted & row["terms"]
            score = 2 * len(common) / max(1, len(wanted) + len(row["terms"]))
            if (len(common) < 3 or score < .45 or wire.conflict(title, row["title"])
                    or claims.contradicts(title, row["title"])):
                continue
            other = stated_counts(row["title"])
            if any(counts[k] != other[k] for k in counts.keys() & other.keys()):
                continue
            kind = "review-candidate"
        key = (score, -row["first"].timestamp(), row["url"])
        if not best or key > best[0]:
            best = key, kind, row
    return best[1:] if best else ("no-match", None)


def fingerprint(url):
    return hashlib.sha256(url.encode()).hexdigest()[:16]


def compare(panel, indexed, now, *, control=False, local=False):
    health, refs = references(panel, now, CONTROLS if control else PANEL)
    clocks, rows, monitored = indexed
    results = []
    for ref in sorted(refs, key=lambda x: x["at"]):
        at = ref["at"]
        item = dict(publisher=ref["publisher"], category=ref["topic"], published=wire.iso(at),
                    reference=fingerprint(ref["link"]))
        if local:
            item.update(title=ref["title"], link=ref["link"])
        # The complete grace period must have elapsed in the *wire*, with
        # at least two observations, before a negative result is reportable.
        before = [t for t in clocks if t <= at]
        after = [t for t in clocks if t > at]
        if now - at < GRACE:
            item["state"] = "pending"
        elif control and not any(t <= at for t, _ in monitored.get(ref["publisher"], [])):
            item["state"] = "pre-monitoring"
        elif (not before or len(after) < 2 or after[-1] < at + GRACE or now - after[-1] > MAX_GAP
              or any(b - a > MAX_GAP for a, b in zip([before[-1], *after], after))):
            item["state"] = "incomplete"
        else:
            kind, row = match(ref, rows, control)
            item["state"] = kind
            if control and not row:
                if not any(t > at and status in {"ok", "filtered", "partial-undated", "unchanged"}
                           for t, status in monitored[ref["publisher"]]):
                    item["state"] = "source-unavailable"
                elif wire.wire_noise(ref["title"], "regional"):
                    item["state"] = "excluded-format"
                elif not wire.editorial_keep(ref["title"], ref["publisher"]):
                    item["state"] = "excluded-editorial"
            if row:
                item["wireRef"] = fingerprint(row["url"])
                if local:
                    item.update(wireTitle=row["title"], wireLink=row["url"])
                item["edition"] = wire.iso(row["first"])
                stages = row["stages"]
                item["stage"] = ("top" if "top" in stages else "wire" if not stages else
                                 "ranked" if stages.get("checkedTop") else "ranked-top-unknown")
                if kind in {"same-report", "same-headline"}:
                    for stage in ("ranked", "top"):
                        if stage in stages:
                            item[stage + "Edition"] = wire.iso(stages[stage])
                    prior = [t for t in clocks if t < row["first"]]
                    if prior and row["first"] - prior[-1] <= MAX_GAP:
                        item["minutes"] = round((row["first"] - at).total_seconds() / 60, 1)
        results.append(item)
    return dict(panel=health, editions=len(clocks), states=dict(Counter(i["state"] for i in results)), details=results)


def read(name):
    try:
        return json.loads((ROOT / "data" / (name + ".json")).read_text())
    except (OSError, ValueError):
        return {}


def run(now, local=False):
    feed = read("feed")
    if not feed or wire.held_news_urls() or feed.get("curatedOnly") or feed.get("heldTitleKeys") or feed.get("moderationRevision"):
        return {"status": "withheld"}
    catalog = PANEL | CONTROLS
    with ThreadPoolExecutor(5) as pool:
        panel = dict(zip(catalog, pool.map(capture, catalog.values())))
    indexed = index(history(), now)
    return {"at": wire.iso(now), "press": compare(panel, indexed, now, local=local),
            "controls": compare(panel, indexed, now, control=True, local=local),
            **notice_coverage.assess(feed, read("situation"), read("official-records"), now)}


def summary(result):
    if result.get("status") == "withheld":
        return "Coverage audit withheld during moderation."
    lines = ["## Development coverage", "",
             "The sample counts publisher headlines. Several headlines may describe one incident.",
             "Review candidates and missing matches require human review. Only identical headlines receive a timing estimate.",
             "Signed minutes compare the first observed wire edition with publisher time. Negative means the wire was earlier.", ""]
    for field, label in (("press", "Outside publisher sample"), ("controls", "Direct feed controls")):
        report = result[field]
        good = sum(v == "ok" for v in report["panel"].values())
        lines += ["### " + label, f"{good}/{len(report['panel'])} feeds usable · {report['editions']} fresh editions",
                  ", ".join(f"{name} ({status})" for name, status in report["panel"].items() if status != "ok"),
                  " · ".join(f"{k} {v}" for k, v in sorted(report["states"].items())) or "No eligible references",
                  "", "| Publisher | UTC | Topic | Finding | Highest stage | Minutes | Reference |",
                  "|---|---|---|---|---|---:|---|"]
        for r in report["details"][:80]:
            lines.append(f"| {r['publisher']} | {r['published']} | {r['category']} | {r['state']} | "
                         f"{r.get('stage','–')} | {r.get('minutes','–')} | {r['reference']} |")
        if len(report["details"]) > 80:
            lines.append("Remaining rows are in the job log.")
        lines.append("")
    lines += ["### Official records", "UKMTO uses two collection paths for the same issuer. NGA names are search clues only."]
    for field in ("ukmto", "nga"):
        data = result[field]
        if data["status"] != "ok":
            lines.append(f"- {field.upper()} unavailable ({data['reason']})")
        elif field == "ukmto":
            lag = data["lag"]["wire"]
            lines.append(f"- UKMTO {data['matched']}/{data['notices']} latest records on wire, {data['ranked']} ranked, "
                         f"{data['pending']} pending, {data['missing']} missing. Median publication to wire observation "
                         f"{lag['medianMinutes'] if lag['samples'] else 'unavailable'} min ({lag['samples']} timed, {lag['excluded']} excluded).")
        else:
            lines.append(f"- NGA {data['named']} named threats, {data['unmatched']} without a vessel name match on the current wire.")
        if data.get("omitted"):
            lines.append(f"- {data['omitted']} additional records beyond the detail limit.")
        for r in data["details"]:
            if r["state"] in ("missing", "unmatched") or (r["state"] == "matched" and not r["rank"]):
                lines.append(f"  - {r.get('notice') or r.get('id')} · {r['state']} · review")
    return "\n".join(lines)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="Include analyst review text and links outside CI")
    args = parser.parse_args()
    result = run(datetime.now(timezone.utc), args.local and not os.environ.get("CI"))
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        Path(path).write_text(summary(result) + "\n", encoding="utf8")
    if os.environ.get("GITHUB_ACTIONS") and result.get("ukmto", {}).get("missing"):
        print("::warning::The wire lacks at least one latest numbered UKMTO notice after the grace period.")
    print(json.dumps(result, indent=2))
