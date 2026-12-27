"""Offline checks using the issuers' actual RSS and Atom date and link formats."""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from financial_records import collect

NOW = datetime(2026, 12, 27, 10, tzinfo=timezone.utc)
AE_FEED = "https://centralbank.ae/en/rss-feed/news-and-insights/"
BH_FEED = "https://www.cbb.gov.bh/media-center/feed/"
TR_FEED = "https://www.tcmb.gov.tr/wps/wcm/connect/EN/TCMB+EN/Bottom+Menu/Other/RSS/Data"
AE_URL = "https://centralbank.ae/en/news-and-publications/news-and-insights/press-release/base-rate/"
BH_URL = "https://www.cbb.gov.bh/media-center/cbb-treasury-bills-oversubscribed-273/"
TR_URL = "https://www.tcmb.gov.tr/wps/wcm/connect/en/tcmb+en/main+menu/statistics/interest+rate+statistics/weekly"


def rss(*items):
    body = "".join(
        f"<item><title>{title}</title><link>\n{url} </link><pubDate>\n{day} </pubDate></item>"
        for title, url, day in items
    )
    return f'<rss version="2.0"><channel><title>News</title>{body}</channel></rss>'.encode()


def atom(url):
    return f"""<feed xmlns="http://www.w3.org/2005/Atom">
        <updated>Jan 7, 2018, 10:22:50 AM</updated>
        <entry><title type="text"><![CDATA[Weekly Flow Interest and Profit Rate Statistics]]></title>
        <link rel="alternate" type="text/html" href="{url}"/>
        <published>Dec 24, 2026, 5:00:00 PM</published>
        <updated>Dec 24, 2026, 5:00:03 PM</updated></entry>
    </feed>""".encode()


FEEDS = {
    AE_FEED: rss(("CBUAE base rate decision", AE_URL, "23 December 2026")),
    BH_FEED: rss(("CBB Treasury Bills Oversubscribed", BH_URL, "Mon, 21 Dec 2026 10:35:18 +0000")),
    TR_FEED: atom(TR_URL.replace("https:", "http:")),
}


def fetch(url):
    if url not in FEEDS:
        raise OSError("offline")
    return FEEDS[url]


def source(doc, key):
    match, = [s for s in doc["sources"] if s["id"] == key]
    return match


def test_issuer_formats_preserve_publication_precision_and_identity():
    doc = collect({}, NOW, set(), fetch)
    assert doc["version"] == 1
    assert sorted((r["sourceId"], r["country"], r["kind"], r["publishedAt"], r["url"])
                  for r in doc["records"]) == [
        ("ae-news", "AE", "release", "2026-12-23", AE_URL),
        ("bh", "BH", "release", "2026-12-21T10:35:18Z", BH_URL),
        ("tr-data", "TR", "statistics", "2026-12-24T14:00:00Z", TR_URL),
    ]
    for key in ("ae-news", "bh", "tr-data"):
        issuer = source(doc, key)
        assert issuer["status"] == "ok"
        assert issuer["checkedAt"] == issuer["lastSuccessAt"] == "2026-12-27T10:00:00Z"
    assert source(doc, "kw")["status"] == "unavailable"


def test_spoofed_destinations_and_cross_issuer_substitution():
    feeds = {
        AE_FEED: rss(("Policy rate decision", AE_URL.replace(".ae/", ".ae.example/"), "23 December 2026"),
                     ("Wrong bank reserves", BH_URL, "23 December 2026"),
                     ("Bank staff football event", AE_URL + "football/", "23 December 2026"),
                     ("CBUAE base rate decision", AE_URL, "23 December 2026")),
        BH_FEED: rss(("Treasury bills", BH_URL.replace(".bh/", ".bh@example.org/"),
                      "Mon, 21 Dec 2026 10:35:18 +0000")),
        TR_FEED: atom(TR_URL.replace(".tr/", ".tr.example/")),
    }

    def spoofed(url):
        return feeds.get(url, b"")

    assert [r["url"] for r in collect({}, NOW, set(), spoofed)["records"]] == [AE_URL]


def test_cooldown_and_outage_keep_actual_last_success():
    first = collect({}, NOW, set(), fetch)
    attempts = []

    def offline(url):
        attempts.append(url)
        raise OSError("offline")

    cached = collect(first, NOW + timedelta(hours=5, minutes=59), set(), offline)
    assert not set(FEEDS).intersection(attempts)
    assert source(cached, "bh") == source(first, "bh")
    assert cached["records"] == first["records"]

    retry = collect(cached, NOW + timedelta(hours=6), set(), offline)
    assert set(FEEDS).issubset(attempts)
    assert retry["records"] == first["records"]
    issuer = source(retry, "bh")
    assert issuer["status"] == "retained"
    assert issuer["lastSuccessAt"] == "2026-12-27T10:00:00Z"
    assert issuer["checkedAt"] == "2026-12-27T16:00:00Z"


def test_holds_apply_even_when_no_refresh_due():
    first = collect({}, NOW, set(), fetch)
    cached = collect(first, NOW + timedelta(minutes=1), {AE_URL}, fetch)
    assert {r["url"] for r in cached["records"]} == {BH_URL, TR_URL}


def test_calendar_day_cutoff_rechecked_on_cached_records():
    start = NOW.replace(hour=23)
    feed = rss(("Base rate decision eligible through today", AE_URL, "12 November 2026"),
               ("Expired base rate decision", AE_URL + "expired/", "11 November 2026"),
               ("Future base rate decision", AE_URL + "future/", "28 December 2026"),
               ("Base rate decision invalid date", AE_URL + "invalid/", "31 November 2026"))

    def dated(url):
        if url == AE_FEED:
            return feed
        raise OSError("offline")

    first = collect({}, start, set(), dated)
    assert [r["url"] for r in first["records"]] == [AE_URL]
    cached = collect(first, start + timedelta(hours=1), set(), dated)
    assert cached["records"] == []


def test_cached_records_must_have_been_valid_at_last_success():
    first = collect({}, NOW, set(), fetch)
    record = next(row for row in first["records"] if row["sourceId"] == "bh")
    first["records"].extend([
        dict(record, url=BH_URL + "later/", publishedAt="2026-12-27T10:00:30Z"),
        dict(record, url=BH_URL + "country/", country="AE"),
        dict(record, url=BH_URL + "../elsewhere/"),
        dict(record, url=BH_URL.replace(".bh/", ".bh.example/")),
    ])
    cached = collect(first, NOW + timedelta(minutes=1), set(), fetch)
    assert [row["url"] for row in cached["records"] if row["sourceId"] == "bh"] == [BH_URL]


def test_retry_after_and_transient_schedule_never_relabel_an_outage():
    from urllib.error import HTTPError, URLError
    from financial_records import retry_time, failure_code
    from ssl import SSLError

    def unavailable(url):
        if url == BH_FEED:
            raise URLError(TimeoutError("sensitive text"))
        return fetch(url)

    first = collect({}, NOW, set(), unavailable)
    assert source(first, "bh")["retryAt"] == "2026-12-27T11:00:00Z"
    early = collect(first, NOW + timedelta(minutes=59), set(), fetch)
    assert source(early, "bh") == source(first, "bh")
    recovered = collect(early, NOW + timedelta(hours=1), set(), fetch)
    assert source(recovered, "bh")["status"] == "ok"
    assert "retryAt" not in source(recovered, "bh")
    assert source(recovered, "ae-news") == source(first, "ae-news")
    for code, header, hours in [(403, "", 6), (429, "28800", 8), (503, "", 1),
                                 (503, "Sun, 27 Dec 2026 14:00:00 GMT", 4), (503, "bad", 6)]:
        error = HTTPError(BH_FEED, code, "private", {"Retry-After": header}, None)
        assert retry_time(error, NOW) == NOW + timedelta(hours=hours)
        assert failure_code(error) == f"HTTP {code}"
    assert retry_time(URLError(SSLError("test")), NOW) == NOW + timedelta(hours=6)


def test_certificate_error_without_verify_code_cannot_block_other_sources():
    from ssl import SSLCertVerificationError
    from urllib.error import URLError

    def certificate_error(url):
        if url == BH_FEED:
            raise URLError(SSLCertVerificationError("missing trust"))
        return fetch(url)

    doc = collect({}, NOW, set(), certificate_error)
    assert source(doc, "bh")["status"] == "unavailable"
    assert source(doc, "ae-news")["status"] == "ok"
