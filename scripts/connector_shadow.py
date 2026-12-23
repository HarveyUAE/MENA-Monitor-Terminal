"""Native, bounded, non-publishing provider benchmark. No ChatGPT dependency."""
import argparse
import http.client
import json
import math
import os
import re
import urllib.error
import urllib.request
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import official_matches as official
import safe_http

EXA = "https://api.exa.ai/search"
FMP = "https://financialmodelingprep.com/stable/quote"
MAX_EVENTS = 10
MAX_RESULTS = 5
MAX_RESPONSE = 1_000_000
# Exact, initially reviewed public primary-record domains. No arbitrary redirects, wildcards, or user URLs.
PRIMARY_HOSTS = frozenset({
    "www.spa.gov.sa", "spa.gov.sa", "www.qatarenergy.qa", "qatarenergy.qa",
    "ifsahdocs.boursakuwait.com.kw", "ssf.gov.sy", "www.ssf.gov.sy",
    "www.mofa.gov.ae", "mofa.gov.ae", "www.mofa.gov.sa", "mofa.gov.sa",
    "www.mofa.gov.qa", "mofa.gov.qa", "www.opec.org", "opec.org",
    "www.adnoc.ae", "adnoc.ae", "www.aramco.com", "aramco.com",
    "www.imf.org", "imf.org", "www.worldbank.org", "worldbank.org",
})
KEY_RE = re.compile(r"^[A-Za-z0-9_-]{6,128}$")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    handler_order = 100

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.URLError("provider redirect blocked")


def request_json(url, headers, body=None):
    """Send credentials only to fixed HTTPS provider endpoints, never to candidate URLs."""
    parts = urlsplit(url)
    if url != EXA and not (
        urlunsplit((parts.scheme, parts.netloc, parts.path, "", "")) == FMP
        and not parts.fragment
    ):
        raise ValueError("unapproved provider endpoint")
    request = urllib.request.Request(
        url, data=json.dumps(body).encode() if body is not None else None,
        headers={"Accept": "application/json", **headers},
        method="POST" if body is not None else "GET",
    )
    opener = safe_http.build_opener()
    opener.add_handler(NoRedirect())
    safe_http.check_url(request)
    with opener.open(request, timeout=20) as response:
        return json.loads(safe_http.read_capped(response, MAX_RESPONSE))


def parse_time(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            # A date-only source is not an exact observation time.
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                return None
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def candidate_url(value):
    if not isinstance(value, str) or len(value) > 1000 or re.search(r"[\x00-\x20\\]", value):
        return None
    try:
        p = urlsplit(value)
        if (p.scheme != "https" or p.hostname not in PRIMARY_HOSTS
                or p.username or p.password or p.port not in (None, 443)
                or p.netloc.lower() != p.hostname or not p.path or p.path == "/"):
            return None
    except ValueError:
        return None
    # Preserve only known record identifiers, not tracking parameters, tokens or arbitrary query strings.
    query = ""
    if p.query:
        fields = parse_qsl(p.query, keep_blank_values=True)
        if (p.hostname in {"qatarenergy.qa", "www.qatarenergy.qa"} and len(fields) == 1
                and fields[0][0] == "ItemId" and re.fullmatch(r"[0-9]{1,12}", fields[0][1])):
            query = urlencode(fields)
        else:
            return None
    return urlunsplit(("https", p.hostname, p.path, query, ""))


def record_key(url):
    """One key per record: SPA and the ministries serve the same page with and without www."""
    p = urlsplit(url)
    return (p.hostname.removeprefix("www."), p.path.rstrip("/"), p.query)


def eligible_events(feed, now, held_raw=""):
    """Every recent event without a primary record. Fail closed on hold, stale snapshot or bad schema."""
    if held_raw.strip():
        try:
            holds = json.loads(held_raw)
        except (TypeError, ValueError):
            return [], "hold_configuration_invalid"
        if not isinstance(holds, list) or any(not isinstance(x, str) for x in holds):
            return [], "hold_configuration_invalid"
        if holds:
            return [], "editorial_hold"
    if not isinstance(feed, dict):
        return [], "invalid_feed"
    coverage = feed.get("coverage")
    checked = parse_time(feed.get("checkedAt"))
    if (not isinstance(coverage, dict) or coverage.get("state") != "fresh"
            or coverage.get("servedStale") or coverage.get("providerDegraded")
            or feed.get("curatedOnly") or feed.get("heldTitleKeys") or not checked
            or checked > now + timedelta(minutes=5) or now - checked > timedelta(minutes=90)):
        return [], "snapshot_unavailable_or_stale"
    if not isinstance(feed.get("events"), list):
        return [], "invalid_events"
    headlines = defaultdict(list)
    for item in feed.get("items") or []:
        if isinstance(item, dict) and isinstance(item.get("title"), str):
            headlines[item.get("eventId")].append(item["title"])
    rows, seen = [], set()
    for event in feed["events"]:
        if not isinstance(event, dict) or not event.get("digestEligible") or event.get("primaryRecords") != []:
            continue
        eid, rev = event.get("eventId"), event.get("evidenceRevision")
        title, theatre = event.get("title"), event.get("theatre")
        last = parse_time(event.get("last"))
        if (not all(isinstance(x, str) and KEY_RE.fullmatch(x) for x in (eid, rev))
                or not isinstance(title, str) or not 5 <= len(title) <= 300
                or not isinstance(theatre, str) or not theatre or not last
                or last > now + timedelta(minutes=5) or now - last > timedelta(hours=72)
                or eid in seen):
            continue
        seen.add(eid)
        first = parse_time(event.get("first"))
        rows.append({"eventId": eid, "evidenceRevision": rev, "title": title, "theatre": theatre,
                     "first": min(first, last) if first else last, "last": last,
                     "headlines": [title, *headlines[eid]]})
    return rows, "ready"


def select_events(rows, limit=MAX_EVENTS):
    groups = defaultdict(deque)
    for row in rows:
        groups[row["theatre"]].append(row)
    # Preserve feed ordering inside each theatre; round-robin gives quieter theatres a slot.
    result = []
    limit = max(0, min(MAX_EVENTS, limit))
    while groups and len(result) < limit:
        for theatre in list(groups):
            result.append(groups[theatre].popleft())
            if not groups[theatre]:
                del groups[theatre]
            if len(result) >= limit:
                break
    return result


def plan_events(feed, now, held_raw="", limit=MAX_EVENTS):
    rows, state = eligible_events(feed, now, held_raw)
    return select_events(rows, limit), state


def exa_search(event, api_key, send=request_json):
    last = event["last"]
    query = f'Find the original official announcement or filing for this reported event: {event["title"]}.'
    body = {"query": query, "type": "auto", "numResults": MAX_RESULTS,
            "includeDomains": sorted(PRIMARY_HOSTS),
            "startPublishedDate": iso(last - timedelta(days=3)),
            "endPublishedDate": iso(last + timedelta(days=1))}
    result = send(EXA, {"x-api-key": api_key, "Content-Type": "application/json"}, body)
    if not isinstance(result, dict) or not isinstance(result.get("results"), list):
        raise ValueError("malformed search response")
    rows, seen, rejected = [], set(), {"unusable": 0, "language": 0, "duplicate": 0, "differentStory": 0}
    for row in result["results"][:MAX_RESULTS]:
        if not isinstance(row, dict):
            rejected["unusable"] += 1
            continue
        url = candidate_url(row.get("url"))
        raw_date = row.get("publishedDate")
        date = parse_time(raw_date)
        if not url or (date and not last - timedelta(days=3) <= date <= last + timedelta(days=1)):
            rejected["unusable"] += 1
            continue
        if record_key(url) in seen:
            rejected["duplicate"] += 1
            continue
        seen.add(record_key(url))
        # The provider always returns its nearest pages, related or not. The title is read here and never stored.
        title = row.get("title")
        if isinstance(title, str) and title.strip() and not official.english(title):
            rejected["language"] += 1
            continue
        share = official.match(event, title, date)
        if share is None:
            rejected["differentStory"] += 1
            continue
        precision = "unknown"
        if date:
            precision = "day" if raw_date == date.date().isoformat() else "provider_reported"
        rows.append({"status": "unverified_discovery", "corroboration": False, "productionReady": False,
                     "url": url, "publishedDate": iso(date) if date else None,
                     "datePrecision": precision, "share": share})
    return rows, rejected


def fmp_probe(api_key, now, send=request_json):
    if not api_key:
        return {"status": "not_configured", "requests": 0}
    url = FMP + "?" + urlencode({"symbol": "BZUSD", "apikey": api_key})
    try:
        rows = send(url, {})
        row = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}
        timestamp, price = row.get("timestamp"), row.get("price")
        if (row.get("symbol") != "BZUSD" or isinstance(timestamp, bool) or not isinstance(timestamp, (int, float))
                or isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0):
            return {"status": "rejected_quote", "requests": 1}
        observed = datetime.fromtimestamp(timestamp, timezone.utc)
        if observed > now + timedelta(minutes=5) or now - observed > timedelta(days=4):
            return {"status": "stale_or_future_quote", "requests": 1}
        # Do not redistribute the licensed quote; probe only metadata, nothing published into the market panel.
        return {"status": "quote_retrieved_review_required", "requests": 1, "symbol": "BZUSD",
                "observedAt": iso(observed), "instrument": "Brent futures; contract month not verified"}
    except (OSError, http.client.HTTPException, ValueError, TypeError, OverflowError):
        return {"status": "provider_error", "requests": 1}


def evaluate(feed, now, env, live=False, send=request_json, collect=None):
    live = live and env.get("MENA_CONNECTOR_SHADOW_ENABLED") == "true"
    eligible, state = eligible_events(feed, now, env.get("MENA_HELD_NEWS_URLS", ""))
    events = select_events(eligible)
    # Only source metadata go into the public repository's short-lived Actions artifact.
    out = {"schemaVersion": 3, "mode": "shadow_live" if live else "plan", "status": state,
           "checkedAt": feed.get("checkedAt") if isinstance(feed, dict) else None,
           "generatedAt": iso(now), "eligible": len(eligible), "eligibleSelected": len(events),
           "officialFeeds": {"status": "not_run", "records": 0, "failed": [], "events": []},
           "requests": {"exa": 0}, "events": [],
           "fmp": {"status": "not_run", "requests": 0},
           "waldo": {"status": "deferred_standalone_api_access"},
           "productionWrites": False}
    if state != "ready":
        return out
    if not live:
        out["status"] = "plan_only"
        out["events"] = [{k: e[k] for k in ("eventId", "evidenceRevision", "theatre")} for e in events]
        return out
    # The free sources run first over every eligible event. Exa is asked only about events they did not match, so
    # whatever it returns is what it adds.
    records, failed = (collect or official.collect)()
    matched = official.attach(eligible, records)
    out["officialFeeds"] = {
        "status": "incomplete" if failed else "complete", "records": len(records), "failed": failed,
        "events": [{**{k: e[k] for k in ("eventId", "evidenceRevision", "theatre")}, "matches": matched[e["eventId"]]}
                   for e in eligible if e["eventId"] in matched]}
    events = select_events([e for e in eligible if e["eventId"] not in matched])
    out["eligibleSelected"] = len(events)
    if failed:
        out["status"] = "baseline_incomplete"  # do not pay for a comparison that has nothing to compare with
        return out
    exa = (env.get("EXA_API_KEY") or "").strip()
    if not exa:
        out["status"] = "exa_key_missing"
        return out
    for event in events:
        row = {k: event[k] for k in ("eventId", "evidenceRevision", "theatre")}
        row["candidates"] = []
        out["events"].append(row)
        try:
            out["requests"]["exa"] += 1
            row["candidates"], row["rejected"] = exa_search(event, exa, send)
            row["status"] = "unverified_discovery" if row["candidates"] else "no_candidate"
        except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError):
            row["status"] = "provider_error"
            out["status"] = "circuit_open"
            return out
    if env.get("MENA_FMP_SHADOW_ENABLED") == "true":
        out["fmp"] = fmp_probe(env.get("FMP_API_KEY"), now, send)
        if out["fmp"]["status"] == "provider_error":
            out["status"] = "circuit_open"
    return out


def scorecard(out):
    """The part kept for review: free matches in full, and counts only for the paid provider's results."""
    rejected = defaultdict(int)
    for row in out["events"]:
        for reason, count in row.get("rejected", {}).items():
            rejected[reason] += count
    return {**{k: out[k] for k in ("schemaVersion", "mode", "status", "checkedAt", "generatedAt", "eligible",
                                   "officialFeeds", "productionWrites")},
            "exa": {"searches": out["requests"]["exa"],
                    "eventsAdded": [row["eventId"] for row in out["events"] if row.get("candidates")],
                    "rejected": dict(rejected)}}


def markdown(card):
    feeds, exa = card["officialFeeds"], card["exa"]
    cell = lambda text: re.sub(r"[|\[\]<>`\\\r\n]", " ", text)
    lines = ["### Official statement shadow", "",
             f"Status `{card['status']}`. Unverified matches for review. Nothing was published.", "",
             "| | Events |", "|---|---:|",
             f"| Eligible, no primary record | {card['eligible']} |",
             f"| Matched by free official feeds | {len(feeds['events'])} |",
             f"| Added by Exa ({exa['searches']} searches) | {len(exa['eventsAdded'])} |", ""]
    if feeds["events"]:
        lines += ["| Event | Source | Kind | Share | Statement |", "|---|---|---|---:|---|"]
        lines += [f"| {row['eventId']} | {m['host']} | {m['kind']} | {m['share']} | {cell(m['title'])} |"
                  for row in feeds["events"] for m in row["matches"]]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feed", type=Path, default=Path("data/feed.json"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scorecard", type=Path, help="also write the summary kept for the 30-event review")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    feed = json.loads(args.feed.read_text(encoding="utf-8"))
    out = evaluate(feed, datetime.now(timezone.utc), os.environ, args.live)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    card = scorecard(out)
    if args.scorecard:
        args.scorecard.write_text(json.dumps(card, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(markdown(card))
    print(json.dumps({k: out[k] for k in ("status", "eligibleSelected", "requests", "productionWrites")}))


if __name__ == "__main__":
    main()
