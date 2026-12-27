"""A direct feed can suppress its mirror only if it contains usable publisher links."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
from urllib.response import addinfourl

import fetch_feeds as f
import safe_http

NOW = datetime(2026, 12, 27, 16, tzinfo=timezone.utc)
TITLE = "More than 6,000 flee Sudan’s Gallabat areas after RSF attack, IOM says"


def routes(name):
    return (next(feed for feed in f.FEEDS if feed[0] == name),
            next(feed for feed in f.FEEDS if f.GN_FALLBACK.get(feed[1]) == name))


def test_direct_hosts_are_publisher_specific():
    for name, host in f.FALLBACK_HOSTS.items():
        assert f.verified_publisher_url(name, routes(name)[0][1])
        for site in (host, "www." + host, host.upper() + ":443"):
            assert f.verified_publisher_url(name, f"https://{site}/article?id=1")
        for site in (host + ".example", "wrong.example", "x." + host, host + ":8080",
                     "other@" + host, host + "@wrong.example", "wrong.example\\" + host):
            assert not f.verified_publisher_url(name, f"https://{site}/news")
        for url in ("http://" + host, None, "https://[", "https://" + host + "\n.bad"):
            assert not f.verified_publisher_url(name, url)


def test_mixed_host_entries_keep_valid_reports(monkeypatch):
    direct, mirror = routes("Arab News")
    good = dict(title="Saudi Arabia approves new budget", date=f.iso(NOW), link="https://arabnews.com/node/100")
    def serve(feed, cache):
        assert feed == direct
        cache["ETag"] = "mixed"
        return feed, [good, dict(good, link="https://wrong.example/budget")], ""
    monkeypatch.setattr(f, "FEEDS", [direct, mirror])
    monkeypatch.setattr(f, "get", serve)
    health = {}
    rows, reachable, attempted = f.collect(NOW, health)
    assert [row["url"] for row in rows] == [good["link"]]
    assert (reachable, attempted) == (1, 1)
    stats = health[f.feed_key(direct)]
    assert stats["excluded"] == {"invalidLink": 1} and "validator" not in stats
    assert stats["status"] == "ok" and f.direct_healthy(direct[0], health)


def test_invalid_recent_links_activate_verified_mirror_then_recover(monkeypatch):
    direct, mirror = routes("Sudan Tribune")
    good = dict(title=TITLE, date=f.iso(NOW), link="https://sudantribune.com/article/322794")
    bad = [dict(good, link="https://wrong.example/article/322794"), dict(good, link="https://sudantribune.com/"),
           dict(good, date="unknown"), dict(good, date=f.iso(NOW - timedelta(days=5)))]
    via = dict(good, src=direct[0], srcUrl="https://sudantribune.com", link="https://news.google.com/rss/articles/id")
    responses = iter([(direct, bad), (mirror, [via]), (direct, [good])])
    def serve(feed, cache):
        expected, rows = next(responses)
        assert feed == expected and not cache
        if feed == direct:
            cache["ETag"] = "publisher"
        return feed, rows, ""
    monkeypatch.setattr(f, "FEEDS", [direct, mirror])
    monkeypatch.setattr(f, "get", serve)
    health = {}
    rows, reachable, attempted = f.collect(NOW, health)
    assert [row["source"] for row in rows] == ["Sudan Tribune (via Google News)"]
    assert (reachable, attempted) == (2, 2)
    stats = health[f.feed_key(direct)]
    assert stats["status"] == "invalid-links" and stats["status"] in f.UNUSABLE_FEED_STATUSES
    assert stats["excluded"] == {"invalidLink": 2, "expired": 1} and stats["invalidDates"] == 1
    assert "validator" not in stats and not f.direct_healthy(direct[0], health)
    rows, reachable, attempted = f.collect(NOW + timedelta(minutes=15), health)
    assert [row["source"] for row in rows] == ["Sudan Tribune"]
    assert (reachable, attempted) == (1, 1) and health[f.feed_key(mirror)]["standby"]


def test_redirect_chain_stays_with_publisher_and_304_preserves_validator(monkeypatch):
    direct, _ = routes("Arab News")
    sibling = "https://arabnews.com/rss"
    pages = [(302, sibling), (302, "https://wrong.example/rss"), (302, sibling), (200, None), (304, None)]
    requested = []
    def serve(handler, req):
        requested.append(req.full_url)
        status, target = pages.pop(0)
        headers = {"location": target} if target else {"ETag": "v1"}
        response = addinfourl(BytesIO(b"<rss><channel><item><title>Saudi Arabia budget</title></item></channel></rss>"),
                              headers, req.full_url, status)
        response.msg = "test"
        return response
    monkeypatch.setattr(safe_http, "_public_host", lambda host: True)
    monkeypatch.setattr(safe_http._HttpsHandler, "https_open", serve)
    cache = {"ETag": "old"}
    _, rows, error = f.get(direct, cache)
    assert rows is None and error and not cache and requested == [direct[1], sibling]
    _, rows, error = f.get(direct, cache)
    assert rows and not error and not cache
    cache["ETag"] = "v1"
    assert f.get(direct, cache) == (direct, [], "")
    assert cache == {"ETag": "v1", "unchanged": True}
