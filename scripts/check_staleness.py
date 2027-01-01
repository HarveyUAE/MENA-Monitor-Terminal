#!/usr/bin/env python3
"""Fail when a published data file is older than its freshness limit.

feed.json is refreshed every 15 minutes (the page shows "delayed" after 20), so 90 minutes
means several consecutive refreshes were missed. desk.json is edited less often, so it gets 72 hours.
The scenario sets and the regional snapshot inside desk.json carry their own assessment dates and use the
page's own limits (48 and 8 hours, THRESHOLDS in index.html), so a judgement panel cannot go stale while
desk.json as a whole still looks fresh. The other collectors are checked against a few missed runs.
Limits can be overridden with FEED_MAX_MINUTES, DESK_MAX_HOURS, SCENARIO_MAX_HOURS, SCORES_MAX_HOURS, SNAPSHOT_MAX_HOURS,
and BRIEF_MAX_HOURS. With STALENESS_REPORT set, the problems are also written to that file.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def end_of_day(stamp, now):
    """A date-only value counts as the end of that UTC day (as MenaProv.toMs does on the page), never later than now."""
    stamp = stamp.replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
    return min(stamp, now) if now and stamp.date() == now.date() else stamp


def parse_time(value, now=None):
    if not isinstance(value, str):
        return None
    text = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            return end_of_day(datetime.fromisoformat(text), now)
        except ValueError:
            return None
    try:
        return end_of_day(datetime.strptime(text, "%d %b %Y"), now)
    except ValueError:
        pass
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def newest(doc, keys, now=None):
    """Newest timestamp among top-level keys. A key may also be a function that picks values out of the document."""
    stamps = []
    if isinstance(doc, dict):
        for key in keys:
            for value in (key(doc) if callable(key) else [doc.get(key)]):
                stamps.append(parse_time(value, now))
    stamps = [stamp for stamp in stamps if stamp]
    return max(stamps) if stamps else None


def check(name, path, keys, limit, now):
    """Return a problem description, or None when the file is fresh enough."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf8"))
    except (OSError, ValueError) as error:
        return f"{name}: cannot read {path} ({error})"
    stamp = newest(doc, keys, now)
    if not stamp:
        return f"{name}: no valid timestamp for this check"
    age = now - stamp
    if age > limit:
        return f"{name}: last updated {stamp.isoformat()} ({int(age.total_seconds() // 60)} minutes ago, limit {int(limit.total_seconds() // 60)})"
    if age < -timedelta(hours=1):
        return f"{name}: timestamp {stamp.isoformat()} is in the future"
    return None


def desk_rows(doc, column):
    cols = doc.get("cols") if isinstance(doc, dict) else None
    rows = cols.get(column) if isinstance(cols, dict) else None
    return [row for row in rows if isinstance(row, list) and len(row) == 2 and isinstance(row[1], dict)] if isinstance(rows, list) else []


def scenario_checks(path, limit, now):
    """One problem per scenario set whose own assessment date is older than limit."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf8"))
    except (OSError, ValueError):
        return []  # an unreadable desk.json is already reported by the desk check
    rows = desk_rows(doc, "scenarios")
    if not rows:
        return ["data/desk.json: no scenario sets found"]
    problems = []
    for set_id, body in rows:
        problem = check(f"data/desk.json scenarios.{set_id}", path, (lambda d, b=body: [b.get("asOf")],), limit, now)
        if problem:
            problems.append(problem)
    return problems


def advice_checks(data, names):
    return {name: max((c[key].get("checkedAt") or "" for c in data["countries"].values() if c.get(key)), default="") for key, name in names.items()}


def opec_ahead(calendar):
    """OPEC's site has refused our reads since 30 November 2026, and it names one meeting at a time, months ahead. While the
    meeting we hold is still to come the page is right, so the refusal is a notice; once it has passed it is an incident."""
    today = datetime.now(timezone.utc).date().isoformat()
    return any(str(item.get("id")).startswith("opec-") and str(item.get("date")) >= today for item in calendar.get("items") or [])


# A file stays fresh while any one of its sources answers, so each source is also held to its own limit.
SOURCES = (
    ("situation.json", lambda d: {k: s.get("lastSuccessAt") for k, s in (d.get("sources") or {}).items()}, 24),
    ("signals.json", lambda d: {f"{s.get('name')} {s.get('kind') or ''}".strip(): s.get("checked") for s in d.get("sources") or []}, 48),
    # A calendar source keeps the time of its last good read while it is failing.
    ("calendar.json", lambda d: {k: s.get("checkedAt") for k, s in (d.get("sources") or {}).items() if k != "opec" or not opec_ahead(d)}, 72),
    # A publisher listed as a link only has nothing to read.
    ("research.json", lambda d: {s.get("name"): s.get("lastSuccessfulCheck") for s in d.get("sources") or [] if s.get("status") != "directory"}, 72),
    # Each source's newest check: the file's own time moves while only one of them answers.
    ("travel-advice.json", lambda d: advice_checks(d, {"us": "US travel advice", "uk": "UK travel advice", "de": "Germany's travel advice",
                                                       "alerts": "US embassy alerts", "health": "US health notices"}), 48),
    # An embassy that always refuses would hide behind the others.
    ("travel-advice.json", lambda d: {f"US embassy alerts, {key}": row["alerts"].get("checkedAt") or row["alerts"].get("since")
                                      for key, row in d["countries"].items() if row.get("alerts")}, 10 * 24),
    # Canada remakes its file only now and then, and its check time is the file's own.
    ("travel-advice.json", lambda d: advice_checks(d, {"ca": "Canada's travel advice"}), 30 * 24),
    ("commodities.json", lambda d: {s.get("id"): s.get("lastSuccessAt") for s in d.get("series") or []}, 72),
    # A list that has never been read carries no time, which is reported too.
    ("official-records.json", lambda d: {**{row["name"]: row.get("checkedAt") for row in d["sanctions"]["lists"].values()},
                                         "US navigation warnings": d["warnings"].get("checkedAt")}, 72),
)


# The age of what a source says, not of our last look at it: a file that is read every hour and never changes looks fresh above.
# (file, the newest dated item of each source, days, whether passing the limit is an incident or a notice). Think tanks publish
# when they like, so their silence is only a notice.
def newest_by(rows, name, stamp):
    out = {}
    for row in rows or []:
        if isinstance(row, dict) and row.get(name):
            out[row[name]] = max(out.get(row[name], ""), str(row.get(stamp) or ""))
    return out


def readings(data, group):
    kind = lambda s: "monthly" if s.get("frequency") == "Monthly" else "urea" if s.get("id") == "urea" else "daily"
    return {f"{s.get('title') or s.get('id')}, newest reading": (s.get("observations") or [[""]])[-1][0]
            for s in data.get("series") or [] if kind(s) == group}


def publications(data):
    newest = newest_by(data.get("items"), "org", "date")
    return {f"{name}, newest publication": newest.get(name) for name in
            {*newest, *(s.get("name") for s in data.get("sources") or [] if s.get("lastSuccessfulCheck"))}}   # one never read is named above


TRACKED = {"crossings": "Hormuz crossings", "oilOut": "Hormuz oil", "gasOut": "Hormuz gas", "dryCargo": "Hormuz dry cargo",
           "fujairah": "Fujairah loadings", "babCrossings": "Bab el-Mandeb crossings"}
CONTENT = (
    ("portwatch.json", lambda d: {f"{name}, newest day": (d.get(key) or {}).get("through") for key, name in TRACKED.items()}, 5, True),
    ("portwatch.json", lambda d: {"PortWatch, newest day": d.get("through")}, 10, True),
    ("commodities.json", lambda d: readings(d, "daily"), 12, True),
    ("commodities.json", lambda d: readings(d, "urea"), 20, True),   # its market has been quiet for two weeks at a time
    ("commodities.json", lambda d: readings(d, "monthly"), 80, True),   # dated on the first of the month they cover
    ("calendar.json", lambda d: {"opec, held date still to come": d["sources"]["opec"]["checkedAt"]} if opec_ahead(d) else {}, 3, False),
    ("research.json", publications, 45, False),
)
EARLY = .8   # say so before a limit is reached, while there is time to look


def source_checks(data, now, notices=None):
    """Sources past their limit. One past EARLY of it, or silent where silence is no incident, goes to `notices` instead."""
    problems, notices = [], [] if notices is None else notices
    table = [(file, stamps, timedelta(hours=limit), True) for file, stamps, limit in SOURCES] + \
            [(file, stamps, timedelta(days=limit), incident) for file, stamps, limit, incident in CONTENT]
    for file, stamps, limit, incident in table:
        try:
            found = stamps(json.loads((data / file).read_text(encoding="utf8")))
        except (OSError, ValueError, AttributeError, TypeError, LookupError):
            continue  # an unreadable file is already reported by its own check
        for name, value in found.items():
            stamp = parse_time(value, now)
            if not stamp:
                notices.append(f"source {name} (data/{file}): no date, so never read or missing")
                continue
            if now - stamp <= limit * EARLY:
                continue
            line = (f"source {name} (data/{file}): last updated {stamp.isoformat()} "
                    f"({int((now - stamp).total_seconds() // 60)} minutes ago, limit {int(limit.total_seconds() // 60)})")
            (problems if incident and now - stamp > limit else notices).append(line)
    return problems


def credit_checks(data, notices=None):
    """An AI account that refuses calls. Said first, because it can be why the briefs, facts and reviews below grow old."""
    from ai_usage import STATE
    since, replied = {}, {}
    for provider, (refused_key, reply_key) in STATE.items():
        refused, replies = [], []
        for path in sorted((data / "ai-usage").glob("*.json")):
            try:
                store = json.loads(path.read_text(encoding="utf8"))
                refused.append(parse_time(store.get(refused_key)))
                replies.append(parse_time(store.get(reply_key)))
            except (OSError, ValueError, AttributeError):
                continue
        # A reply to any script after a note means credit came back, also for a script that has not run since.
        replied[provider] = max((s for s in replies if s), default=None)
        refused = [s for s in refused if s and (not replied[provider] or s > replied[provider])]
        if refused:
            since[provider] = min(refused)
    problems = []
    if "gemini" in since:
        covered = replied["openrouter"] and replied["openrouter"] > since["gemini"] and "openrouter" not in since
        main = replied["openai"] and replied["openai"] > since["gemini"] and "openai" not in since
        if main:   # OpenAI does the work, and Gemini is asked too seldom for its next reply to clear this
            if notices is not None:
                notices.append(f"The backup for AI writing is out of credit: Gemini refused a call on {since['gemini'].isoformat()} and has not answered since")
        else:
            problems.append(("AI writing runs on the backup" if covered else "AI writing has stopped") + ": the Gemini account is out of prepaid "
                            f"credits (first refused {since['gemini'].isoformat()}). Add credits at https://aistudio.google.com/projects. "
                            "Briefs, facts and theatre reviews resume by themselves")
    if "openai" in since:
        problems.append(f"AI writing: OpenAI refuses calls (first {since['openai'].isoformat()}): its credit is used up or the key "
                        "is no longer valid. Check https://platform.openai.com/settings/organization/billing. The other providers do its work meanwhile, if they have credit")
    if "openrouter" in since:
        problems.append(f"AI writing: OpenRouter refuses calls (first {since['openrouter'].isoformat()}): its credits are used up or the key "
                        "is no longer valid. Check https://openrouter.ai/settings/credits. The other providers do its work meanwhile, if they have credit")
    return problems


def limit_checks(data, now):
    """The daily limit on AI spending was reached today, which is why some texts wait until midnight UTC."""
    held = []
    for path in sorted((data / "ai-usage").glob("*.json")):
        try:
            if json.loads(path.read_text(encoding="utf8")).get("limitedOn") == now.strftime("%Y-%m-%d"):
                held.append(path.stem)
        except (OSError, ValueError, AttributeError):
            continue
    return [f"Daily AI limit reached today: {', '.join(held)} wait until 00:00 UTC. The repository variable AI_DAILY_USD changes the limit"] if held else []


def silent_feeds(data, now):
    """Notices for news feeds that look healthy and are not: one that answers but has published nothing for a month (a feed
    the publisher has abandoned), and one refused for a week that has no working backup. The wire carries on without them,
    so these are notices for the run log and never an incident."""
    try:
        health = json.loads((data / "feed.json").read_text(encoding="utf8")).get("health") or {}
    except (OSError, ValueError, AttributeError):
        return []
    found = []
    for row in health.values():
        if not isinstance(row, dict) or row.get("standby"):
            continue
        read, latest = parse_time(row.get("lastOk"), now), parse_time(row.get("latestPublishedAt"), now)
        if row.get("fails"):
            if (row.get("fallback") or {}).get("status") != "ok" and read and now - read > timedelta(days=7):
                found.append(f"{row.get('name')}: not read since {read.date()}, and it has no working backup")
        elif latest and now - latest > timedelta(days=30):
            found.append(f"{row.get('name')}: answers, but its newest item is from {latest.date()}")
    return sorted(set(found))


def consistency_checks(data, now):
    """Figures that two parts of the page quote from one source must agree: the brief's scenario odds with the
    scenario sets, and the Hormuz tile on the Today ticker with IMF PortWatch (brief_odds.py keeps them in step)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import brief_odds
    try:
        desk = json.loads((data / "desk.json").read_text(encoding="utf8"))
    except (OSError, ValueError):
        return []
    try:
        portwatch = json.loads((data / "portwatch.json").read_text(encoding="utf8"))
    except (OSError, ValueError):
        portwatch = {}
    edition = brief_odds.latest_edition(desk)
    found = brief_odds.mismatches(edition, (desk.get("cols") or {}).get("scenarios")) if edition else []
    found += brief_odds.kpi_mismatches(desk, portwatch, now)
    try:
        ai_brief = json.loads((data / "ai-brief.json").read_text(encoding="utf8")).get("brief")
    except (OSError, ValueError, AttributeError):
        ai_brief = None
    if isinstance(ai_brief, dict):
        found += [f"AI daily brief panel: {line}"
                  for line in brief_odds.mismatches(ai_brief, (desk.get("cols") or {}).get("scenarios"))]
    return [f"figures disagree: {line}" for line in found]


def worker_answer(url):
    """(status, parsed body) from the Worker, or (0, None) when it does not answer in three tries."""
    for attempt in range(3):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "mena-risk-terminal/1.0"})
            with urllib.request.urlopen(request, timeout=15) as response:
                return response.status, json.loads(response.read(2_000_000))
        except urllib.error.HTTPError as error:
            status = error.code
        except (OSError, ValueError):
            status = 0
        if attempt < 2:
            time.sleep(3)
    return status, None


WORKER_LIMIT = timedelta(minutes=50)   # three missed starts, for the alert
ONE_START = timedelta(minutes=16)      # one missed start, for the backup: starting a job twice does no harm


def worker_checks(base, now, limit=WORKER_LIMIT):
    """(problems, notices) for the live Worker. The Worker starts this check too, so only the backup, or a run that GitHub's own
    schedule starts, can find it stopped or its GitHub token expired."""
    status, health = worker_answer(base + "/health")
    if not isinstance(health, dict):
        return [f"Worker /health does not answer (status {status}): live headlines and the refresh schedule may be down"], []
    problems, notices = [], []
    last = health.get("lastDispatch") or {}
    started = parse_time(last.get("at"), now)
    if not health.get("refresh"):
        problems.append("Worker has no GitHub token, so it cannot start the refresh jobs")
    elif not started or now - started > limit:
        problems.append(f"Worker last started the refresh jobs at {last.get('at') or 'an unknown time'} (limit {limit // timedelta(minutes=1)} minutes)")
    elif last.get("failed") and last.get("failed") == last.get("total"):
        problems.append("Worker could not start any refresh job on its last run: its GitHub token may have expired")
    # The map loses two layers, but nothing published is wrong, so this is a notice and not an incident.
    status, aircraft = worker_answer(base + "/adsb/mil")
    if not isinstance(aircraft, dict) or not isinstance(aircraft.get("ac"), list):
        notices.append(f"Aircraft layers on the map have no data: the Worker's /adsb/mil answers {status}")
    return problems, notices


def watch_checks(path, now):
    """The checks that start the backup after a missed run. They are worth something only while their wait timer holds them, and a
    check that did not wait passes like any other, so nobody would see it. The workflow writes the list, newest first."""
    try:
        runs = json.loads(Path(path).read_text(encoding="utf8"))
        created = parse_time(runs[0]["created_at"]) if runs else None
        ended = next((run for run in runs if run["conclusion"] == "success"), None)
        held = parse_time(ended["updated_at"]) - parse_time(ended["created_at"]) if ended else None
    except (OSError, ValueError, KeyError, TypeError):
        return [], ["The runs of Backup watch could not be read, so a missing wait timer would not show"]
    problems = []
    if created and now - created > timedelta(minutes=90):
        problems.append(f"Backup watch last ran at {runs[0]['created_at']} (limit 90 minutes), so the backup could take hours to start")
    elif held is not None and not ONE_START <= held <= timedelta(minutes=30):
        problems.append(f"Backup watch waited {held // timedelta(minutes=1)} minutes, so it cannot start the backup in time: set a wait timer of 17 minutes on the backup-watch environment")
    return problems, [] if runs else ["Backup watch has not run yet"]


FAILED_IN_A_ROW = 3


def job_checks(path):
    """Jobs whose last runs on main all failed. A job can fail for days while the files it does not own stay fresh. The workflow
    writes the list: one row a job, its finished runs newest first. Cancelled and skipped runs say nothing."""
    try:
        rows = json.loads(Path(path).read_text(encoding="utf8"))
        ended = [(row["name"], [r["conclusion"] for r in row["runs"] if r["conclusion"] not in ("cancelled", "skipped", "neutral")], row) for row in rows]
    except (OSError, ValueError, KeyError, TypeError):
        return [], ["The recent runs of the jobs could not be read, so a failing job would not show"]
    problems = []
    for name, results, row in ended:
        if len(results) >= FAILED_IN_A_ROW and all(r != "success" for r in results[:FAILED_IN_A_ROW]):
            problems.append(f"Failing job: {name} has failed in each of its last {FAILED_IN_A_ROW} runs. See {row['url']}")
    return problems, []


HAND_CHECKED = {"bypass-routes.json": "Routes around the straits were last checked on {}. Check capacity and flow",
                "bab-exposure.json": "How Bab el-Mandeb reaches each country was last checked on {}. Check each figure"}


def bypass_checks(data, now):
    """The routes around the straits and who depends on them are checked by hand, and a war changes them."""
    found = []
    for name, words in HAND_CHECKED.items():
        path = data / name
        if not path.exists():
            continue
        try:
            checked = datetime.strptime(json.loads(path.read_text(encoding="utf8"))["checkedOn"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except (OSError, ValueError, KeyError, TypeError):
            found.append(f"data/{name}: cannot read when it was checked")
            continue
        if now - checked > timedelta(days=60):
            found.append(f"{words.format(f'{checked:%d %B %Y}')} against the sources in data/{name}")
    return found


def calendar_reviews(data):
    """Dates on the hand-kept or official lists that a later report seems to change. No job may edit those, so they are named here."""
    try:
        rows = json.loads((data / "calendar-reported.json").read_text(encoding="utf8")).get("review") or []
        return [f"Calendar: {row['date']} {row['title']} may have changed, see {row['url']}" for row in rows]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def fatf_checks(data, now):
    """FATF's lists are entered by hand after each plenary (February, June, October): its site refuses automatic readers."""
    try:
        plenary = json.loads((data / "fatf.json").read_text(encoding="utf8"))["nextPlenary"]
        due = datetime.strptime(plenary, "%Y-%m").replace(tzinfo=timezone.utc) + timedelta(days=35)
    except (OSError, ValueError, KeyError, TypeError):
        return ["data/fatf.json: cannot read the date of the next FATF plenary"] if (data / "fatf.json").exists() else []
    return [f"FATF lists: the {plenary} plenary has passed. Check https://www.fatf-gafi.org/en/countries/black-and-grey-lists.html and update data/fatf.json"] if now > due else []


def hours(name, default):
    return timedelta(hours=float(os.environ.get(name, default)))


def main(now=None):
    now = now or datetime.now(timezone.utc)
    feed_limit = timedelta(minutes=float(os.environ.get("FEED_MAX_MINUTES", "90")))
    desk_limit = hours("DESK_MAX_HOURS", "72")
    data = ROOT / "data"
    snapshot = lambda d: [body.get("levelsAssessedAt") or body.get("updated") or body.get("asOf") for key, body in desk_rows(d, "snapshot") if key == "latest"]
    scores = lambda d: [body.get("asOf") for key, body in desk_rows(d, "scorecards") if key == "latest"]
    profiles = lambda d: [body.get("assessedAt") for _, body in desk_rows(d, "profiles")]
    contexts = lambda d: [t.get("assessedAt") for _, body in desk_rows(d, "context")
                          for t in (body.get("theatres") or {}).values() if isinstance(t, dict)]
    chokes = lambda d: [body.get("chokepointsAssessedAt") for key, body in desk_rows(d, "snapshot") if key == "latest"]
    desk_written = lambda d: [*snapshot(d), *[b.get("generatedAt") for _, b in desk_rows(d, "briefs")],
                              *[b.get("assessedAt") for _, b in desk_rows(d, "scenarios")]]
    series = lambda d: [s.get("lastSuccessAt") or s.get("checkedAt") for s in d.get("series", []) if isinstance(s, dict)]
    successful_sources = lambda d: [s.get("checked") for s in d.get("sources", []) if isinstance(s, dict)]
    problems = credit_checks(data) + [p for p in (
        check("data/signals.json", data / "signals.json", (successful_sources,), timedelta(hours=3), now),
        check("data/portwatch.json", data / "portwatch.json", ("checked",), timedelta(hours=3), now),
        check("data/feed.json", data / "feed.json", ("lastSuccessfulCheck",), feed_limit, now),
        # The desk's own asOf was set by the retired Claude sync; the Gemini reviews stamp their own sections.
        check("data/desk.json", data / "desk.json", (desk_written,), desk_limit, now),
        check("data/desk.json profiles (newest Gemini review)", data / "desk.json", (profiles,),
              hours("PROFILES_MAX_HOURS", "192"), now),
        check("data/desk.json context (newest Gemini review)", data / "desk.json", (contexts,),
              hours("CONTEXT_MAX_HOURS", "192"), now),
        check("data/desk.json chokepoints", data / "desk.json", (chokes,), hours("CHOKEPOINTS_MAX_HOURS", "48"), now),
        check("data/desk.json snapshot", data / "desk.json", (snapshot,), hours("SNAPSHOT_MAX_HOURS", "8"), now),
        check("data/desk.json scorecards.latest", data / "desk.json", (scores,), hours("SCORES_MAX_HOURS", "168"), now),
        # Collectors, with room for a few missed runs: situation every 15 minutes, research every 2 hours,
        # TV every 3 hours, calendar every 6 hours, commodities four times a day, theatre levels and AI brief every 6 hours.
        check("data/situation.json", data / "situation.json", ("checkedAt",), timedelta(hours=3), now),
        check("data/research.json", data / "research.json", ("checkedAt", "updated"), timedelta(hours=12), now),
        check("data/tv.json", data / "tv.json", ("updated",), timedelta(hours=12), now),
        check("data/calendar.json", data / "calendar.json", ("checkedAt",), timedelta(hours=24), now),
        check("data/commodities.json", data / "commodities.json", (series,), timedelta(hours=36), now),
        check("data/theatre-levels.json", data / "theatre-levels.json", ("generatedAt",), timedelta(hours=36), now),
        check("data/ai-brief.json", data / "ai-brief.json", ("generatedAt",), timedelta(hours=30), now),
    ) if p]
    # The story index is written with feed.json by the headline job. Until the first run publishes it the page reads
    # feed.json instead, so a missing file is not stale; once it exists it must be as fresh as the wire.
    if (data / "facts.json").exists():   # hourly; the writers go without it after five hours
        problem = check("data/facts.json", data / "facts.json", ("generatedAt",), timedelta(hours=8), now)
        problems += [problem] if problem else []
    problems += ([] if any(p.startswith("data/ai-brief.json:") for p in problems) else brief_day(data, now)) + fatf_checks(data, now) + bypass_checks(data, now)
    if (data / "listed-ships.json").exists():
        def parts(d):   # the oldest of the four; one that has never been read is a problem too
            times = [(d.get(p) or {}).get("checkedAt") for p in ("crossings", "transfers", "loadings", "area")]
            return [min(times)] if all(times) else []
        problem = check("data/listed-ships.json", data / "listed-ships.json", (parts,), timedelta(hours=26), now)
        problems += [problem] if problem else []
    if (data / "news.json").exists():
        problem = check("data/news.json", data / "news.json", ("lastSuccessfulCheck",), feed_limit, now)
        problems += [problem] if problem else []
    # Files added after the others: a missing one is not stale.
    quotes = lambda d: [q.get("checkedAt") for q in d.values() if isinstance(q, dict)]
    rates = lambda d: [r.get("asOf") for r in d.get("rates") or [] if isinstance(r, dict)]
    for file, keys, limit in (("market-quotes.json", (quotes,), timedelta(hours=3)),
                              ("shipping.json", (rates,), timedelta(days=21)),
                              ("travel-advice.json", ("checkedAt",), timedelta(hours=24)),
                              ("connectivity.json", ("generatedAt",), timedelta(hours=8)),
                              ("official-records.json", ("generatedAt",), timedelta(hours=14)),   # every six hours
                              ("calendar-reported.json", ("checkedAt",), timedelta(hours=48)),
                              ("layers/gps.json", ("generatedAt",), timedelta(hours=12))):
        if (data / file).exists():
            problem = check(f"data/{file}", data / file, keys, limit, now)
            problems += [problem] if problem else []
    early = limit_checks(data, now)
    credit_checks(data, early)
    early += calendar_reviews(data)
    problems += source_checks(data, now, early)
    for notice in early:
        print(f"::warning title=Close to its limit, or quiet::{notice}")
    if os.environ.get("STALENESS_NOTICES"):   # shown under the problems when an alert is open; never opens one
        Path(os.environ["STALENESS_NOTICES"]).write_text("".join(f"* {notice}\n" for notice in early), encoding="utf8")
    problems += scenario_checks(data / "desk.json", hours("SCENARIO_MAX_HOURS", "48"), now)
    # The daily brief is dated by its Gulf day, so 36 hours after the end of that day means a morning was missed.
    briefs = lambda d: [body.get("date") for _, body in desk_rows(d, "briefs")]
    problem = check("data/desk.json briefs (daily brief)", data / "desk.json", (briefs,), hours("BRIEF_MAX_HOURS", "36"), now)
    problems += [problem] if problem else []
    problems += consistency_checks(data, now)
    if os.environ.get("CHECK_WORKER"):
        found, notices = worker_checks(os.environ["CHECK_WORKER"].rstrip("/"), now)
        problems += found
        # A stopped Worker leaves no checks behind, which is no fault of theirs.
        if os.environ.get("CHECK_WATCH") and not found:
            watch, more = watch_checks(os.environ["CHECK_WATCH"], now)
            problems += watch
            notices += more
        for notice in notices:
            print(f"::warning::{notice}")
    if os.environ.get("CHECK_JOBS"):
        found, notices = job_checks(os.environ["CHECK_JOBS"])
        problems += found
        for notice in notices:
            print(f"::warning::{notice}")
    for notice in silent_feeds(data, now):
        print(f"::warning title=Silent news feed::{notice}")
    for problem in problems:
        print(f"::error::{'' if problem.startswith(('figures disagree', 'Worker ', 'Backup watch', 'AI writing', 'Failing job')) else 'Stale data: '}{problem}")
    if not problems:
        print("All published data files are within their freshness limits.")
    report = os.environ.get("STALENESS_REPORT")
    if report:
        # Read by the workflow to open, update or close the single "Data staleness alert" issue.
        lines = [f"- {problem}" for problem in problems]
        Path(report).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf8")
    return 1 if problems else 0


REMIND = timedelta(hours=23, minutes=30)   # an hourly run a little early still gives one reminder a day
MARKER = re.compile(r"<!-- alerted (\{.*?\}) -->")


def brief_day(data, now):
    """The day's brief is due by 08:00 in Dubai. A rewrite late last night looks fresh by its age, so go by its date."""
    local = now.astimezone(timezone(timedelta(hours=4)))
    try:
        day = str(json.loads((data / "ai-brief.json").read_text(encoding="utf8"))["brief"]["date"])
    except (OSError, ValueError, KeyError, TypeError):
        return []   # the age check above covers a file that cannot be read
    return [f"data/ai-brief.json: no brief for today; the newest is for {day}"] if local.hour >= 12 and day < local.date().isoformat() else []


def problem_key(line):
    """What is wrong, without what changes from one hour to the next: dates, ages, counts and limits."""
    line = line.removeprefix("- ")
    stale = re.match(r"(.+?): last updated ", line)
    return re.sub(r"\s+", " ", re.sub(r"\d[\dT:+.,-]*", "#", stale[1] if stale else line)).replace("--", "-").strip()[:160]


def alert(report, previous, now):
    """(whether to fail the run, the marker for the issue). GitHub sends an email for each failed run, so a run fails when something
    new breaks, and once a day while anything stays broken. The issue itself is updated every hour. A problem that comes and goes
    keeps its place in the marker for a day, so it does not send an email each time."""
    try:
        stamps = {key: at for key, at in json.loads(MARKER.search(previous)[1]).items() if parse_time(at) and now - REMIND < parse_time(at) <= now}
    except (TypeError, ValueError, AttributeError):
        stamps = {}
    keys = {problem_key(line) for line in report.splitlines() if line.startswith("- ")}
    due = bool(keys - stamps.keys())
    if due:   # one email covers everything now open
        stamps.update(dict.fromkeys(keys, now.isoformat(timespec="seconds")))
    return due, f"<!-- alerted {json.dumps(stamps, sort_keys=True)} -->\n"


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:   # exit 3 when the Worker does not start the refresh jobs; anything else is not an answer
        found, _ = worker_checks(os.environ["CHECK_WORKER"].rstrip("/"), datetime.now(timezone.utc), ONE_START)
        print("\n".join(found) or "The Worker starts the refresh jobs.")
        sys.exit(3 if found else 0)
    if sys.argv[1:2] == ["--alert"]:   # exit 1 when this run should fail
        _, _, report, previous, marker = sys.argv
        fail, text = alert(Path(report).read_text(encoding="utf8"), Path(previous).read_text(encoding="utf8"), datetime.now(timezone.utc))
        Path(marker).write_text(text, encoding="utf8")
        sys.exit(1 if fail else 0)
    sys.exit(main())
