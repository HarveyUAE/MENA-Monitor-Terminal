"""Official travel advice for the scorecard countries, written to data/travel-advice.json.

The US State Department publishes one level per place (public domain); the UK Foreign Office publishes a status and the date of
its last change (Open Government Licence v3.0); Canada publishes a level for every country (Open Government Licence - Canada);
Germany's Foreign Office publishes, as open data, whether a formal travel warning is in force. Only the level or status, its
date and a link are kept. US embassies add dated security alerts and the US CDC health notices (both public domain).
All are advice to those governments' own travellers, so the page shows them beside the risk scores and never adds them in.

A government that cannot be read keeps its last answers, with the time they were last checked.
"""
import html
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from atomic_io import write_json  # noqa: E402
from safe_http import fetch_bytes  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "data" / "travel-advice.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; MENA-Monitor/1.0; +https://harveyuae.github.io/MENA-Monitor-Terminal/)"}
US_FEED = "https://travel.state.gov/_res/rss/TAsTWs.xml"
US_PAGE = "https://travel.state.gov/content/travel/en/traveladvisories/traveladvisories.html"
UK_API = "https://www.gov.uk/api/content/foreign-travel-advice/"
UK_PAGE = "https://www.gov.uk/foreign-travel-advice/"
CA_FEED = "https://data.international.gc.ca/travel-voyage/index-alpha-eng.json"
CA_PAGE = "https://travel.gc.ca/destinations/"
DE_FEED = "https://www.auswaertiges-amt.de/opendata/travelwarning"
DE_PAGE = "https://www.auswaertiges-amt.de/de/ReiseUndSicherheit"
CDC_FEED = "https://wwwnc.cdc.gov/travel/rss/notices.xml"
ALERT_DAYS = 30
ALERTS_KEPT = 2
EMBASSIES_A_RUN = 8   # hourly; refusals permitting, every embassy is read several times a day
EMBASSY_PAUSE = 2
EMBASSY_REFUSALS = 3
# An embassy's alert list also carries holiday hours, voting and passport notices.
ALERT = re.compile(r"\b(Security|Demonstration|Health|Weather|Natural Disaster|Emergency|Travel)\s+Alert\b|\b(Worldwide Caution)\b", re.I)
# Scorecard id: (name in the US feed, address on GOV.UK)
COUNTRIES = {
    "AE": ("United Arab Emirates", "united-arab-emirates"), "SA": ("Saudi Arabia", "saudi-arabia"), "QA": ("Qatar", "qatar"),
    "KW": ("Kuwait", "kuwait"), "OM": ("Oman", "oman"), "BH": ("Bahrain", "bahrain"), "EG": ("Egypt", "egypt"),
    "IQ": ("Iraq", "iraq"), "JO": ("Jordan", "jordan"), "IR": ("Iran", "iran"), "IL": ("Israel", "israel"),
    "TR": ("Turkey", "turkey"), "LB": ("Lebanon", "lebanon"), "SD": ("Sudan", "sudan"), "YE": ("Yemen", "yemen"),
    "SY": ("Syria", "syria"), "LY": ("Libya", "libya"), "TN": ("Tunisia", "tunisia"), "DZ": ("Algeria", "algeria"),
    "MA": ("Morocco", "morocco"),
}
UK_STATUS = {"avoid_all_travel_to_whole_country", "avoid_all_but_essential_travel_to_whole_country",
             "avoid_all_travel_to_parts", "avoid_all_but_essential_travel_to_parts"}
# How GOV.UK names a country in its warnings where that differs from the US name.
UK_NAMES = {"turkey": "Turkey|Türkiye"}
TITLE = re.compile(r"^(.*?)\s*[-–—]\s*Level\s+([1-4])\b")


def iso_day(value):
    """The day of an RSS or ISO date, or "" when it is not one."""
    text = str(value or "").strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        pass
    for parse in (lambda: datetime.strptime(text, "%a, %d %b %Y"), lambda: parsedate_to_datetime(text)):
        try:
            return parse().date().isoformat()
        except (ValueError, TypeError, IndexError):
            continue
    return ""


def us_levels(xml):
    """{scorecard id: {"level", "date", "url"}} from the State Department feed."""
    names = {us.casefold(): key for key, (us, _) in COUNTRIES.items()} | {"türkiye": "TR"}
    out = {}
    for item in ElementTree.fromstring(xml).iter("item"):
        match = TITLE.match((item.findtext("title") or "").strip())
        key = match and names.get(match[1].casefold())
        date = iso_day(item.findtext("pubDate"))
        if not key or not date:
            continue
        link = (item.findtext("link") or "").strip()
        row = {"level": int(match[2]), "date": date,
               "url": link if link.startswith("https://travel.state.gov/") else US_PAGE}
        if key not in out or row["date"] > out[key]["date"]:
            out[key] = row
    return out


PORTION = r"(?:all of|the whole of|the rest of|the remainder of|all other parts of|all parts of|anywhere in)"


def warning_text(details):
    """The plain text of the page's "Warnings and insurance" part, which holds the warnings themselves."""
    body = next((p.get("body") for p in details.get("parts") or [] if p.get("slug") == "warnings-and-insurance"), "")
    if isinstance(body, list):
        body = " ".join(str(x.get("content") or "") for x in body if isinstance(x, dict))
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(body or ""))))


def full_status(status, text, name):
    """GOV.UK marks a country "parts" even when its warnings together cover all of it: all travel to Sudan but for two places,
    or all but essential travel to "the rest of Saudi Arabia". It also leaves out a lesser warning for some countries. The
    warning's own words decide, and can only add to the published status."""
    found = set(status)
    if not found:
        return found
    whole = (rf"(?:{PORTION} )?(?:the )?(?:kingdom of |republic of )?(?:{name})\b(?!['’-]|\s+borders?\b)|{PORTION} the country\b")
    for kind, words in (("avoid_all_travel", "all travel"), ("avoid_all_but_essential_travel", "all but essential travel")):
        if re.search(rf"\b{words} (?:to|in):? (?:{whole})", text, re.I):
            found = found - {kind + "_to_parts"} | {kind + "_to_whole_country"}
    if "avoid_all_but_essential_travel_to_whole_country" not in found and re.search(r"\ball but essential travel\b", text, re.I):
        found.add("avoid_all_but_essential_travel_to_parts")
    return found


def uk_name(slug):
    return UK_NAMES.get(slug) or re.escape(next(us for us, key in COUNTRIES.values() if key == slug))


def uk_status(page, slug):
    """{"status", "date", "url"}, or None when the answer is not the advice page asked for. No warning is an empty status."""
    details = page.get("details") or {}
    status = details.get("alert_status")
    date = iso_day(page.get("public_updated_at"))
    if page.get("base_path") != "/foreign-travel-advice/" + slug or not isinstance(status, list) or not date:
        return None
    text = warning_text(details)
    if set(status) - UK_STATUS or not status and re.search(rf"\badvises? against:? all (?:but essential )?travel (?:to|in):? (?:within \d|.{{0,60}}?(?:{uk_name(slug)})\b)", text, re.I):
        return None   # an unknown warning, or one only in the words, must not read as "no warning"
    if "avoid_all_travel_to_whole_country" not in status:   # that one already covers everything
        status = full_status(status, text, uk_name(slug))
    return {"status": sorted(status), "date": date, "url": UK_PAGE + slug}


def uk_all(fetch):
    def one(pair):
        key, (_, slug) = pair
        try:
            return key, uk_status(json.loads(fetch(UK_API + slug, headers=HEADERS, timeout=15)), slug)
        except (OSError, ValueError, AttributeError, TypeError):
            return key, None
    with ThreadPoolExecutor(max_workers=4) as pool:
        return {key: row for key, row in pool.map(one, COUNTRIES.items()) if row}


def plain_text(markup):
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", str(markup or ""), flags=re.I | re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def ca_levels(raw, now):
    """({scorecard id: {"state", "regional", "date", "url"}}, when Canada made the file). The file is not remade every day, so
    its own time is the check time: fetching an old file is not a fresh answer."""
    payload = json.loads(raw)
    made = datetime.fromtimestamp(payload["metadata"]["generated"]["timestamp"], timezone.utc)
    if made > now + timedelta(hours=1):
        raise ValueError("Canada's file is dated in the future")
    out = {}
    for key in COUNTRIES:
        row = payload["data"].get(key) or {}
        slug, date = (row.get("eng") or {}).get("url-slug"), iso_day((row.get("date-published") or {}).get("asp"))
        if row.get("country-iso") != key or row.get("advisory-state") not in (0, 1, 2, 3) or not date or not re.fullmatch(r"[a-z-]+", slug or ""):
            continue
        out[key] = {"state": row["advisory-state"], "regional": bool(row.get("has-regional-advisory")), "date": date, "url": CA_PAGE + slug}
    return out, made.isoformat(timespec="seconds").replace("+00:00", "Z")


def de_warnings(raw):
    """{scorecard id: {"warning": "whole" | "parts" | "none", "date", "url"}} from the Foreign Office's open data."""
    out = {}
    for row in json.loads(raw)["response"].values():
        key = row.get("countryCode") if isinstance(row, dict) else None
        flags = [row.get(f) for f in ("warning", "partialWarning")] if key in COUNTRIES else []
        if not flags or any(type(f) is not bool for f in flags) or type(row.get("lastModified")) is not int:
            continue
        out[key] = {"warning": "whole" if flags[0] else "parts" if flags[1] else "none",
                    "date": datetime.fromtimestamp(row["lastModified"], timezone.utc).date().isoformat(), "url": DE_PAGE}
    return out


def embassy_alerts(xml, code, now):
    """The embassy's own alerts of the last ALERT_DAYS, newest first, each with its first sentence on what happened ("U.S." ends none)."""
    out, home = [], f"https://{code.lower()}.usembassy.gov/"
    for item in ElementTree.fromstring(xml).iter("item"):
        title, link = plain_text(item.findtext("title")), (item.findtext("link") or "").strip()
        kind, date = ALERT.search(title), iso_day(item.findtext("pubDate"))
        if not kind or not date or not link.startswith(home) or not 0 <= (now.date() - datetime.fromisoformat(date).date()).days <= ALERT_DAYS:
            continue
        body = plain_text(item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded"))
        event = re.search(r"\bEvent\s*:\s*(.+?(?<!\b[A-Z])[.!?])(?=\s+[A-Z]|$)", body)
        text = event[1] if event else ""
        out.append({"kind": (kind[1] + " alert" if kind[1] else kind[2]).capitalize(), "date": date, "url": link,
                    "text": text if len(text) <= 320 else text[:317].rsplit(" ", 1)[0] + "…"})
    out.sort(key=lambda row: row["date"], reverse=True)
    # The same warning is often issued again word for word: only its latest issue is kept.
    seen = set()
    out = [row for row in out if not row["text"] or not (row["text"] in seen or seen.add(row["text"]))]
    return out[:ALERTS_KEPT]


def read_embassies(countries, fetch, now, pause=time.sleep):
    """Read the EMBASSIES_A_RUN embassies tried longest ago, one at a time. Their site refuses many requests, so a run stops
    after EMBASSY_REFUSALS and the rest wait for the next hour; what was read before stays, with its own check time."""
    stamp, refused, done = now.isoformat(timespec="seconds").replace("+00:00", "Z"), [], 0
    queue = sorted(COUNTRIES, key=lambda key: (countries[key].get("alerts") or {}).get("triedAt") or "")
    for key in queue[:EMBASSIES_A_RUN]:
        if done or refused:
            pause(EMBASSY_PAUSE)
        entry = countries[key].setdefault("alerts", {"items": []})
        entry["triedAt"] = stamp
        try:
            xml = fetch(f"https://{key.lower()}.usembassy.gov/category/alert/feed/", headers=HEADERS, timeout=10)
            entry.update(items=embassy_alerts(xml, key, now), checkedAt=stamp)
            done += 1
        except (OSError, ValueError, ElementTree.ParseError):
            refused.append(key)
            if len(refused) == EMBASSY_REFUSALS:
                break
    return done, refused


def health_notices(xml):
    """{scorecard id: [{"level", "title", "date", "url"}]} from the US CDC: a notice that names the country in its title, or one
    of Level 2 or more that lists it. The Level 1 lists (measles, dengue) cover most of the world and would sit on every page."""
    items = list(ElementTree.fromstring(xml).iter("item"))
    if not items:
        raise ValueError("no health notices")
    out = {key: [] for key in COUNTRIES}
    for item in items:
        match = re.match(r"Level\s+([1-4])\s*-\s*(.+)", plain_text(item.findtext("title")))
        date, link = iso_day(item.findtext("pubDate")), (item.findtext("link") or "").strip()
        if not match or not date or not link.startswith("https://wwwnc.cdc.gov/"):
            continue
        listed = plain_text(item.findtext("description")).rpartition("Country List")[2] if int(match[1]) >= 2 else ""
        names = {part.strip().casefold() for part in re.split(r"[,:]", listed)}
        for key, (name, _) in COUNTRIES.items():
            if re.search(rf"(?<!South )\b{re.escape(name)}\b", match[2]) or name.casefold() in names:
                out[key].append({"level": int(match[1]), "title": match[2].strip(), "date": date, "url": link})
    return {key: sorted(rows, key=lambda r: (-r["level"], r["title"]))[:4] for key, rows in out.items()}


def merge(old, new, field, now):
    """The new answer with its check time. When a new edition changed the level, the earlier one is kept beside it. A level
    that moves without a new date is a slip in the feed or its correction, not a change of advice."""
    row = {**new, "checkedAt": now}
    if old and old.get("date") != new["date"]:
        if old.get(field) != new[field]:
            row["was"] = old[field]
    elif old and "was" in old and old["was"] != new[field]:
        row["was"] = old["was"]
    return row


def refresh(previous=None, fetch=fetch_bytes, now=None, pause=time.sleep):
    now = now or datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    previous = previous if isinstance(previous, dict) and previous.get("version") == 1 else {}
    countries = {key: dict((previous.get("countries") or {}).get(key) or {}) for key in COUNTRIES}
    found = {}
    try:
        found["us"] = us_levels(fetch(US_FEED, headers=HEADERS, timeout=25))
    except (OSError, ValueError, ElementTree.ParseError) as error:
        print(f"US travel advice unavailable: {type(error).__name__}", file=sys.stderr)
        found["us"] = {}
    found["uk"] = uk_all(fetch)
    stamp, made = datetime.fromisoformat(now.replace("Z", "+00:00")), {}

    def read(source, build):
        """One source; whatever is wrong with it, the others still count."""
        try:
            return build()
        except (OSError, ValueError, KeyError, TypeError, AttributeError, ElementTree.ParseError) as error:
            print(f"{source} unavailable: {type(error).__name__}", file=sys.stderr)
            return None
    canada = read("Canada's travel advice", lambda: ca_levels(fetch(CA_FEED, headers=HEADERS, timeout=25), stamp))
    found["ca"], made["ca"] = canada or ({}, now)
    found["de"] = read("Germany's travel advice", lambda: de_warnings(fetch(DE_FEED, headers=HEADERS, timeout=25))) or {}
    for source, field in (("us", "level"), ("uk", "status"), ("ca", "state"), ("de", "warning")):
        for key, row in found[source].items():
            countries[key][source] = merge(countries[key].get(source), row, field, made.get(source, now))
        if len(found[source]) < len(COUNTRIES):
            missing = ", ".join(sorted(set(COUNTRIES) - set(found[source])))
            print(f"::warning title=Travel advice::{source.upper()}: no answer for {missing}; earlier answers kept")
    if not any(found.values()):
        return None
    done, refused = read_embassies(countries, fetch, stamp, pause)
    print(f"US embassies read: {done}" + (f"; refused: {', '.join(refused)}" if refused else ""))
    health = read("US health notices", lambda: health_notices(fetch(CDC_FEED, headers=HEADERS, timeout=25)))
    for key, rows in (health or {}).items():
        countries[key]["health"] = {"items": rows, "checkedAt": now}
    return {"version": 1, "checkedAt": now, "countries": countries}


def main():
    try:
        previous = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = None
    data = refresh(previous)
    if data is None:
        raise SystemExit("No travel advice could be read; the last file is kept.")
    write_json(OUT, data, indent=1)
    print("Travel advice: " + ", ".join(f"{sum(source in c for c in data['countries'].values())} {source}"
                                        for source in ("us", "uk", "ca", "de", "alerts", "health")))


if __name__ == "__main__":
    main()
