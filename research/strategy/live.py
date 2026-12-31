"""Read-only trial. Publish counts only. No writes to the terminal or model inputs."""
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from strategic import build, instant, read, require

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
URL = "https://political0.substack.com/feed"


def recent_posts(raw, now, allowed):
    require(not re.search(br"<!DOCTYPE|<!ENTITY|\x00", raw, re.I))
    channel = ET.fromstring(raw).find("channel")
    require(channel is not None and (channel.findtext("link") or "").rstrip("/") ==
            "https://political0.substack.com", "unexpected channel")
    hits = set()
    for item in channel.findall("item"):
        url = item.findtext("link") or ""
        if not re.fullmatch(r"https://political0\.substack\.com/p/[^/?#\s]+", url):
            continue
        if not allowed(dict(url=url, title=item.findtext("title") or "")):
            continue
        published = parsedate_to_datetime(item.findtext("pubDate") or "")
        if now - timedelta(days=30) <= published <= now:
            hits.add(url)
    return len(hits)


def publication(now, allowed):
    if os.getenv("CHECK_PUBLICATION") != "true":
        return "disabled"
    if not os.getenv("MENA_HELD_NEWS_URLS"):
        return "holds-unavailable"
    if not allowed(dict(url=URL, title="")):
        return "held"
    import safe_http

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        handler_order = 1

        def redirect_request(self, *args):
            raise OSError("redirect declined")

    try:
        opener = safe_http.build_opener()
        opener.add_handler(NoRedirect())
        with opener.open(URL, timeout=12) as response:
            require(response.geturl() == URL and response.status == 200)
            data = safe_http.read_capped(response, 1500000, seconds=15)
        return recent_posts(data, now, allowed)
    except Exception as exc:
        return "unavailable-" + type(exc).__name__


def run():
    sys.path.insert(0, str(ROOT / "scripts"))
    from fetch_feeds import held_news_urls, news_url_allowed
    holds = held_news_urls()

    def allowed(item):
        return news_url_allowed(item, holds)

    now = datetime.now(timezone.utc)
    feed = read(ROOT / "data/feed.json")
    feed["items"] = [item for item in feed["items"] if allowed(item)]
    report = build(read(HERE / "pilot.json"), feed, now)
    require(report["diagnostic"]["eligible"] == 0)
    age = int((now - instant(feed["updated"])).total_seconds() / 60)
    require(age <= 120 and feed["items"], "stale or empty feed")
    summary = dict(feedAgeMinutes=age, rows=len(feed["items"]),
                   partial=report["feedCoverage"] != "complete",
                   mentionsCappedAt20={k: len(v) for k, v in report["mentionLeads"].items()},
                   topicMatchesCappedAt10={r["analyst"]: len(r["relatedEventKeys"])
                                           for r in report["reviews"]},
                   substackLeads30d=publication(now, allowed), scored=0)
    line = json.dumps(summary, sort_keys=True)
    print(line)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as out:
            out.write("### Research only · counts are not evidence\n\n    " + line + "\n")



if __name__ == "__main__":
    run()
