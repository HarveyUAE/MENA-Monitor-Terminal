#!/usr/bin/env python3
"""Refresh dated policy and geoeconomic events from official source calendars."""
import calendar
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urljoin
from urllib.request import Request
from zoneinfo import ZoneInfo

from safe_http import open_url, read_capped
from taxonomy import theatres_of

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "calendar.json"
REGIONAL = ROOT / "data" / "calendar-regional.json"
FED = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
EIA = "https://www.eia.gov/petroleum/supply/weekly/schedule.php"
OPEC = "https://www.opec.org/press-releases.html"
TCMB = "https://www.tcmb.gov.tr/wps/wcm/connect/en/tcmb%2Ben/main%2Bmenu/announcements/calendar"
DUBAI = ZoneInfo("Asia/Dubai")

MONTHS = {month: number for number, month in enumerate(calendar.month_name) if month}
MONTH_PATTERN = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"


class Text(HTMLParser):
    def __init__(self, fragment):
        super().__init__()
        self.parts = []
        self.feed(fragment)

    def handle_data(self, data):
        self.parts.append(data)


def plain(fragment):
    return " ".join(" ".join(Text(fragment).parts).split())


def fetch(url):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0 (MENA Monitor calendar; https://harveyuae.github.io/MENA-Monitor-Terminal/)"})
    with open_url(request, timeout=12) as response:
        return read_capped(response, 2_000_000).decode(response.headers.get_content_charset() or "utf-8", "replace")


UNSC = re.compile(r"\b(?:UNSC|Security Council)\b", re.I)
IRAN_FILE = re.compile(r"\b(?:Iran\w*|JCPOA|snapback|2231)\b", re.I)
REDSEA_RX = re.compile(r"\b(?:Red Sea|Houthi\w*|Ansar Allah|Yemen\w*|Bab el-Mandeb|Bab al-Mandab)\b", re.I)
HORMUZ_RX = re.compile(r"\bHormuz\b", re.I)
OPEC_RX = re.compile(r"\bOPEC\+?\b", re.I)


def calendar_theatres(row):
    """Theatre keys for the conflict desk: the row's own theatre first, then keyword rules on its text, then the
    shared taxonomy on the title. US petroleum inventories (EIA) belong to opec only, never a conflict theatre."""
    if str(row.get("id", "")).startswith("eia-") or "petroleum inventories" in str(row.get("title", "")).lower():
        return ["opec"]
    title, text = str(row.get("title", "")), str(row.get("title", "")) + " " + str(row.get("context", ""))
    keys = [row["theatre"]] if row.get("theatre") else []
    if UNSC.search(text) and IRAN_FILE.search(text):
        keys.append("iran")
    for rx, key in ((REDSEA_RX, "redsea"), (HORMUZ_RX, "hormuz"), (OPEC_RX, "opec")):
        if rx.search(text):
            keys.append(key)
    keys.extend(theatres_of(title))
    return list(dict.fromkeys(keys))[:3]


def event(event_id, day, title, source, url, theatre, context, *, status="confirmed", relevance="high"):
    row = {
        "id": event_id, "date": day.isoformat(), "title": title, "source": source,
        "url": url, "theatre": theatre, "context": context, "status": status, "relevance": relevance,
    }
    return {**row, "theatres": calendar_theatres(row)}


def fed_schedule(html, today):
    rows = []
    sections = re.split(r'<h4>\s*<a id="(\d+)">(\d{4}) FOMC Meetings</a>\s*</h4>', html)
    for anchor, year, section in zip(sections[1::3], sections[2::3], sections[3::3]):
        year = int(year)
        if year < today.year:
            continue
        meetings = re.split(r'<div class="[^"]*\bfomc-meeting(?:\s+[^"]*)?"[^>]*>', section)
        for meeting in meetings[1:]:
            month_match = re.search(r'fomc-meeting__month[^>]*>(.*?)</div>', meeting, re.S)
            day_match = re.search(r'fomc-meeting__date[^>]*>(.*?)</div>', meeting, re.S)
            if not month_match or not day_match:
                continue
            month = plain(month_match[1])
            days = re.fullmatch(r"(?:(\d{1,2})\s*[-–]\s*)?(\d{1,2})\s*\*?", plain(day_match[1]))
            if not days or month not in MONTHS:
                continue
            day = date(year, MONTHS[month], int(days[2]))
            is_strategy = "Monetary Policy Strategy Meeting" in meeting
            title = "Federal Reserve strategy meeting" if is_strategy else "Federal Reserve rate decision"
            context = ("Monetary policy strategy discussion. The published calendar does not list a rate decision for this meeting." if is_strategy
                       else "The central banks of the UAE, Saudi Arabia, Qatar, Bahrain and Oman peg to the dollar and usually announce their own rate moves within hours of this decision.")
            # The previous meeting confirms the upcoming dates. Publish all future dates
            # as scheduled, since the machine-readable calendar does not separately flag this.
            rows.append(event(f"fed-{year}-{MONTHS[month]:02d}", day, title, "Federal Reserve",
                              f"{FED}#{anchor}", "gulf", context, status="scheduled"))
    if not rows:
        raise ValueError("FOMC meeting dates missing")
    return rows


def table_rows(html):
    for fragment in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.S | re.I):
        yield [plain(cell) for cell in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", fragment, re.S | re.I)]


def tcmb_schedule(html, today):
    schedule = re.search(r">MONETARY POLICY COMMITTEE MEETING AND REPORTS CALENDAR</h2>(.*?)</table>", html, re.S)
    if not schedule:
        raise ValueError("TCMB monetary policy calendar missing")
    rows = []
    releases = [
        (0, "rates", "Turkey central bank rate decision", "Policy rates affect lira financing costs and demand for local-currency assets.", "high"),
        (2, "inflation", "Turkey central bank Inflation Report", "The bank updates its inflation outlook and policy assumptions.", "medium"),
    ]
    for cols in table_rows(schedule[1]):
        if len(cols) < 4:
            continue
        for column, key, title, context, relevance in releases:
            if re.fullmatch(rf"{MONTH_PATTERN} \d{{1,2}}, \d{{4}}", cols[column]):
                day = datetime.strptime(cols[column], "%B %d, %Y").date()
                rows.append(event(f"tcmb-{key}-{day:%Y-%m}", day, title,
                                  "Central Bank of the Republic of Türkiye", TCMB, "turkey", context,
                                  status="scheduled", relevance=relevance))
    if not rows:
        raise ValueError("TCMB scheduled release dates missing")
    return rows


def eia_schedule(html, today):
    schedule = re.search(r"<h3>Release Schedule</h3>(.*?)</table>", html, re.S | re.I)
    if not schedule:
        # The heading is occasionally wrapped in template attributes.
        schedule = re.search(r">Release Schedule</h\d>(.*?)</table>", html, re.S | re.I)
    if not schedule or not re.search(r"Wednesday", plain(schedule[1])):
        raise ValueError("EIA weekly release schedule missing")
    exceptions = {}
    for cols in table_rows(schedule[1]):
        if len(cols) >= 2 and re.fullmatch(rf"{MONTH_PATTERN} \d{{1,2}}, \d{{4}}", cols[0]):
            baseline = datetime.strptime(cols[0], "%B %d, %Y").date() + timedelta(days=5)
            exceptions[baseline] = datetime.strptime(cols[1], "%B %d, %Y").date()
    if not exceptions:
        raise ValueError("EIA holiday exceptions missing")
    last_year = max(exceptions).year
    rows = []
    for offset in range((2 - today.weekday()) % 7 - 7, 91, 7):
        baseline = today + timedelta(days=offset)
        if baseline.year > last_year:
            break
        release = exceptions.get(baseline, baseline)
        if release >= today:
            rows.append(event(f"eia-{baseline}", release, "U.S. weekly petroleum inventories",
                              "U.S. Energy Information Administration", EIA, "opec",
                              "Commercial crude and product stock changes provide context for oil-price reactions to Gulf supply news.",
                              status="scheduled", relevance="medium"))
    return rows


def opec_schedule(html, today, loader=fetch):
    entries = re.findall(
        rf'<h1[^>]*>\s*\d+(?:st|nd|rd|th) OPEC and non-OPEC Ministerial Meeting\s*</h1>'
        rf'\s*<p[^>]*>\s*(\d{{1,2}} {MONTH_PATTERN} \d{{4}})\b'
        r'(?:(?!<h1).)*?<a href="(\./pr-detail/[^"]+\.html)"',
        html, re.S | re.I,
    )
    if not entries:
        raise ValueError("OPEC ministerial release missing")
    announced, href = max((datetime.strptime(day, "%d %B %Y").date(), href) for day, href in entries)
    url = urljoin(OPEC, href)
    detail = plain(loader(url))
    match = re.search(
        rf"hold the (\d+)(?:st|nd|rd|th) OPEC and non-OPEC Ministerial Meeting on "
        rf"(\d{{1,2}} {MONTH_PATTERN} \d{{4}})",
        detail, re.I,
    )
    if not match:
        raise ValueError("Next OPEC ministerial date missing from the latest statement")
    day = datetime.strptime(match[2], "%d %B %Y").date()
    if day <= announced or day < today:
        return []
    return [event(f"opec-ministerial-{match[1]}", day, "OPEC+ ministerial meeting", "OPEC", url,
                  "opec", "Production policy and baselines across participating exporters.")]


GULF_BANKS = "https://www.centralbank.ae/en/"
ARAMCO = "https://www.aramco.com/"


def gulf_banks_after_fed(rows):
    """The dollar-pegged Gulf central banks move with the Fed, so each Fed rate decision is also a Gulf decision day."""
    return [event(f"gccbanks-{row['date']}", date.fromisoformat(row["date"]), "Gulf central bank rate decisions",
                  "Central Bank of the UAE and Gulf peers", GULF_BANKS, "gulf",
                  "The UAE, Saudi, Qatari and Bahraini central banks usually announce matching moves within hours of the Fed, "
                  "late evening or overnight Gulf time, and Oman usually follows. Kuwait pegs to a basket and decides separately.",
                  status="tentative")
            for row in rows if row.get("title") == "Federal Reserve rate decision"]


def aramco_osp(today, months=2):
    """Aramco sets next month's official selling prices early each month. The day is not announced, so these rows are tentative."""
    rows, year, month = [], today.year, today.month
    for _ in range(months + 1):
        day = date(year, month, 5)
        nxt_year, nxt_month = (year + 1, 1) if month == 12 else (year, month + 1)
        if day >= today and len(rows) < months:
            rows.append(event(f"aramco-osp-{nxt_year}-{nxt_month:02d}", day,
                              f"Saudi Aramco crude prices for {calendar.month_name[nxt_month]}", "Saudi Aramco", ARAMCO, "opec",
                              "Aramco usually publishes next month's official selling prices for Asia, Europe and the US early in the month, "
                              "often around the 5th; the exact day is not announced. A cut or rise shows how Riyadh reads demand.",
                              status="tentative"))
        year, month = nxt_year, nxt_month
    return rows


def collect(now, previous, regional, loader=fetch):
    today = now.astimezone(DUBAI).date()
    checked = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    old = previous.get("sources", {})
    items = [row for row in regional if date.fromisoformat(row.get("endDate") or row["date"]) >= today]

    def update(spec):
        key, url, parse = spec
        try:
            rows = parse(loader(url), today)
            return key, {"status": "ok", "checkedAt": checked, "url": url}, rows
        except (ValueError, URLError, OSError) as error:
            print(f"{key}: {error}")
            rows = [row for row in previous.get("items", []) if row["id"].startswith(key + "-")]
            return key, {"status": "retained" if rows else "unavailable", "checkedAt": old.get(key, {}).get("checkedAt"),
                         "url": url}, rows

    specs = (("fed", FED, fed_schedule), ("tcmb", TCMB, tcmb_schedule), ("eia", EIA, eia_schedule),
             ("opec", OPEC, lambda html, day: opec_schedule(html, day, loader)))
    with ThreadPoolExecutor(max_workers=len(specs)) as pool:
        results = list(pool.map(update, specs))
    sources = {key: info for key, info, _ in results}
    items.extend(row for _, _, rows in results for row in rows if date.fromisoformat(row["date"]) >= today)
    fed_rows = next((rows for key, _, rows in results if key == "fed"), [])
    items.extend(row for row in gulf_banks_after_fed(fed_rows) if date.fromisoformat(row["date"]) >= today)
    items.extend(aramco_osp(today))
    items = sorted(({**row, "theatres": calendar_theatres(row)} for row in items), key=lambda row: (row["date"], row["title"]))
    return {"version": 1, "checkedAt": checked, "sources": sources, "items": items}


def main():
    previous = json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {}
    regional = json.loads(REGIONAL.read_text())
    result = collect(datetime.now(timezone.utc), previous, regional)
    target = OUTPUT.with_suffix(".tmp")
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    target.replace(OUTPUT)
    print(f"Calendar contains {len(result['items'])} scheduled events")


if __name__ == "__main__":
    main()
