"""Official US and UK travel advice for the scorecard countries, written to data/travel-advice.json.

The US State Department publishes one level per place (public domain); the UK Foreign Office publishes a status and the date of
its last change (Open Government Licence v3.0). Only the level or status, its date and a link are kept. Both are advice to
those governments' own travellers, so the page shows them beside the risk scores and never adds them in.

A government that cannot be read keeps its last answers, with the time they were last checked.
"""
import html
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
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


def refresh(previous=None, fetch=fetch_bytes, now=None):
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
    for source, field in (("us", "level"), ("uk", "status")):
        for key, row in found[source].items():
            countries[key][source] = merge(countries[key].get(source), row, field, now)
        if len(found[source]) < len(COUNTRIES):
            missing = ", ".join(sorted(set(COUNTRIES) - set(found[source])))
            print(f"::warning title=Travel advice::{source.upper()}: no answer for {missing}; earlier answers kept")
    if not found["us"] and not found["uk"]:
        return None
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
    print(f"Travel advice: {sum('us' in c for c in data['countries'].values())} US, "
          f"{sum('uk' in c for c in data['countries'].values())} UK")


if __name__ == "__main__":
    main()
