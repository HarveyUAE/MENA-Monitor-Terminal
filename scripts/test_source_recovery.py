"""Exercise outages, normal selection and subsequent editions without network access."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from urllib.response import addinfourl

import pytest

import fetch_feeds as f
import safe_http
import source_recovery as r

NOW = datetime(2026, 12, 27, 16, tzinfo=timezone.utc)
STEP = timedelta(minutes=15)
SUDAN = next(feed for feed in f.FEEDS if feed[0] == "Sudan Tribune")
MIRROR = next(feed for feed in f.FEEDS if f.GN_FALLBACK.get(feed[1]) == SUDAN[0])
TAM, AA, AFRICA, KT = r.FEEDS
TITLE = "SAF drone strike kills civilians in Central Darfur’s Zalingei"
LINK = "https://www.radiotamazuj.org/en/news/article/strike-in-darfur"
SUDAN_LINK = "https://sudantribune.com/article/12345/"


def entry(title=TITLE, link=LINK, when=NOW):
    return dict(title=title, link=link, date=f.iso(when))


def setup(monkeypatch, pages):
    calls = []

    def serve(feed, cache):
        calls.append(feed)
        if feed[1] in r.ROUTES:
            assert not cache
            cache["ETag"] = "never-cache-a-changing-scope"
        rows = pages[feed]
        return feed, rows, "" if rows is not None else "<HTTPError 429: Too Many Requests>"

    monkeypatch.setattr(f, "FEEDS", list(pages))
    monkeypatch.setattr(f, "get", serve)
    return calls


def test_trigger_catalog_covers_real_direct_feeds_only():
    assert f.TRIGGER_NAMES <= {r.trigger_name(feed) for feed in f.FEEDS
                               if feed[0] != "GN" and feed[1] not in r.ROUTES}
    assert len({f.feed_key(feed) for feed in f.FEEDS}) == len(f.FEEDS)
    assert not f.TRIGGER_NAMES.intersection(feed[0] for feed in r.FEEDS)


@pytest.mark.parametrize("broken", [None, [], [dict(entry(link=SUDAN_LINK), date="bad")],
                                    [entry(link=SUDAN_LINK, when=NOW - timedelta(days=4))], [entry()]])
def test_first_failure_and_return_without_reannouncing(monkeypatch, broken):
    pages = {SUDAN: broken, TAM: [entry()]}
    calls = setup(monkeypatch, pages)
    health = {}
    new, _, tried = f.collect(NOW, health)
    assert tried == 2 and calls == [SUDAN, TAM]
    row = health[f.feed_key(TAM)]
    assert "validator" not in row and row["recovery"]["triggers"] == [SUDAN[0]]
    first = f.merge(new, [], NOW)
    f.recovery_results(health, first, NOW, True)
    assert row["recovery"]["wire"] == row["recovery"]["added"] == 1
    assert first[0]["source"] == TAM[0] and first[0]["grade"] == "C3"
    pages[SUDAN] = [entry(link=SUDAN_LINK)]
    new, _, tried = f.collect(NOW + STEP, health)
    assert tried == 1 and calls[-1] == SUDAN and row["standby"] and "recovery" not in row
    selected = f.merge(new, first, NOW + STEP)
    assert {x["source"] for x in selected} == {SUDAN[0], TAM[0]}
    assert all(x["storyFirstSeenAt"] == f.iso(NOW) for x in selected)


def test_filtered_primary_does_not_broaden_collection(monkeypatch):
    calls = setup(monkeypatch, {SUDAN: [entry("Local football match", SUDAN_LINK)], TAM: [entry()]})
    health = {}
    assert f.collect(NOW, health) == ([], 1, 1)
    assert calls == [SUDAN] and health[f.feed_key(SUDAN)]["status"] == "filtered"


def test_google_breaker_does_not_stop_direct_backups_or_clear_backoff(monkeypatch):
    searches = [("GN", f.G + str(i), "aggregator", None) for i in range(5)]
    calls = setup(monkeypatch, {**dict.fromkeys(searches), SUDAN: None, MIRROR: [], TAM: [entry()], AA: None})
    health = {f.feed_key(SUDAN): dict(name=SUDAN[0], fails=5, status="failed", next=f.iso(NOW + 6*STEP)),
              f.feed_key(AA): dict(name=AA[0], fails=2, status="failed", next=f.iso(NOW + STEP))}
    rows, reached, attempted = f.collect(NOW, health)
    assert (reached, attempted) == (1, 5) and rows[0]["source"] == TAM[0]
    assert set(calls) == {*searches[:4], TAM}
    assert health[f.feed_key(SUDAN)]["fallback"]["status"] == "deferred"
    assert health[f.feed_key(SUDAN)]["fails"] == 5 and health[f.feed_key(AA)]["fails"] == 2


def test_changing_scope_and_article_identity(monkeypatch):
    morocco = next(feed for feed in f.FEEDS if feed[0] == "Morocco World News")
    prefix = "http://www.africanews.com/2026/12/27/"
    pages = {SUDAN: None, morocco: None, AFRICA: [
        entry(link=prefix + "sudan/"), entry("Mali, Morocco look to deepen cooperation on military infrastructure", prefix + "morocco/"),
        entry("South Sudan military helicopter crash kills 15", prefix + "juba/"),
        entry("Iran says tankers hit mines in Hormuz Strait", prefix + "iran/"),
        entry(link=prefix + "redirect?to=https://example.com/"), entry(link=LINK),
    ]}
    calls = setup(monkeypatch, pages)
    health = {}
    rows, _, _ = f.collect(NOW, health)
    assert calls.count(AFRICA) == 1 and {x["recoveryArea"] for x in rows} == {"Sudan", "Morocco"}
    assert len(rows) == 2 and all(x["url"].startswith("https://www.africanews.com/") for x in rows)
    first = f.merge(rows, [], NOW)
    pages[SUDAN] = [entry(link=SUDAN_LINK)]
    rows, _, _ = f.collect(NOW + STEP, health)
    second = f.merge(rows, first, NOW + STEP)
    f.recovery_results(health, second, NOW + STEP, True)
    assert health[f.feed_key(AFRICA)]["recovery"] == dict(
        areas=["Morocco"], triggers=[morocco[0]], wire=1, added=0)
    f.recovery_results(health, second, NOW + STEP, False)
    assert health[f.feed_key(AFRICA)]["recovery"]["wire"] is None


def test_khaleej_sections_and_same_url_return(monkeypatch):
    business, world, uae = [feed for feed in f.FEEDS if feed[0] == KT[0] and feed != KT]
    base = "https://www.khaleejtimes.com/"
    article = entry("UAE central bank cuts interest rates", base + "business/central-bank-cuts")
    pages = {business: None, world: [entry("Local football match", base+"world/local")],
             uae: [entry("Weekly weather", base+"uae/weather")], KT: [article,
             entry("Iran expands nuclear programme", base+"world/mena/iran"),
             entry("UAE announces new sanctions on Iran", base+"uae/sanctions")]}
    setup(monkeypatch, pages)
    health = {}
    rows, _, _ = f.collect(NOW, health)
    assert len(rows) == 1 and rows[0]["label"] == "business" and rows[0]["source"] == KT[0]
    assert health[f.feed_key(KT)]["recovery"]["areas"] == ["Business"]
    first = f.merge(rows, [], NOW)
    pages[business] = [article]
    rows, _, _ = f.collect(NOW + STEP, health)
    second = f.merge(rows, first, NOW + STEP)
    assert len(second) == 1 and second[0]["firstSeenAt"] == f.iso(NOW) and "recoveryFeed" not in second[0]


def test_pinned_alternate_rejects_section_redirect(monkeypatch):
    requests = []

    def respond(handler, req):
        requests.append(req.full_url)
        res = addinfourl(BytesIO(b""), {"location": AA[1].replace("africa", "economy")}, req.full_url, 302)
        res.msg = "redirect"
        return res

    monkeypatch.setattr(safe_http, "_public_host", lambda host: True)
    monkeypatch.setattr(safe_http._HttpsHandler, "https_open", respond)
    assert f.get(AA, {})[1] is None and requests == [AA[1]]


def test_state_source_and_selection_limit(monkeypatch):
    articles = [entry(title, f"https://www.aa.com.tr/en/africa/sudan/{i}", NOW - i*STEP) for i, title in enumerate([
        TITLE, "Sudan seeks urgent UN Security Council meeting over Ethiopian military intervention",
        "Sudanese army says it destroyed RSF military vehicles near Ethiopian border",
        "Thousands flee escalating fighting in eastern Sudan as UN warns of growing humanitarian risks",
        "Macron urges end to fighting in Sudan after talks with Ethiopian premier",
        "Sudanese army claims it inflicted heavy losses on RSF in West Kordofan"])]
    setup(monkeypatch, {SUDAN: None, AA: articles[::-1]})
    health = {}
    rows, _, _ = f.collect(NOW, health)
    assert len(rows) > r.LIMIT and all(x["label"] == "state" and x["grade"] == "C3" for x in rows)
    selected = f.merge(rows, [], NOW)
    assert {x["url"] for x in selected} == {x["link"] for x in articles[:r.LIMIT]}


def test_refresh_publication_and_holds(tmp_path, monkeypatch):
    import regional_news
    target = tmp_path / "feed.json"
    monkeypatch.setattr(f, "FEED_OUT", str(target))
    monkeypatch.setattr(regional_news, "collect", lambda *a, **kw: {"health": [], "items": []})
    now = datetime.now(timezone.utc)
    holds = f.Holds()
    monkeypatch.setattr(f, "held_news_urls", lambda: holds)
    other = [("Other " + str(i), "https://example.org/" + str(i), "regional", "C3") for i in range(3)]
    pages = {SUDAN: None, TAM: [entry(when=now)]}
    pages.update({feed: [entry("Local football match", "https://example.org/sports", now)] for feed in other})
    setup(monkeypatch, pages)
    f.refresh_headlines()
    feed = json.loads(target.read_text())
    assert feed["count"] == feed["health"][f.feed_key(TAM)]["recovery"]["added"] == 1
    assert feed["health"][f.feed_key(SUDAN)]["status"] == "failed"
    assert feed["items"][0]["recoveryArea"] == "Sudan"
    holds.add(LINK)
    f.refresh_headlines()
    feed = json.loads(target.read_text())
    assert feed["curatedOnly"] and not feed["items"] and not feed["events"]
    assert feed["health"][f.feed_key(TAM)]["recovery"]["wire"] is None


def test_reject_foreign_or_mislabelled_retained_rows_even_when_serving_stale(monkeypatch):
    setup(monkeypatch, {SUDAN: [], TAM: [entry()]})
    rows, _, _ = f.collect(NOW, {})
    [row] = f.merge(rows, [], NOW)
    assert f.valid_source_route(row)
    for bad in (dict(row, source="Sudan Tribune", url="https://fake.test/report"),
                dict(row, recoveryArea="Libya"), dict(row, recoveryFeed=f.feed_key(AA)),
                dict(row, label="official"), dict(row, grade="A1"),
                dict(title=TITLE, t=f.iso(NOW), source="Sudan Tribune", url="https://fake.test/xyz")):
        assert f.merge([], [bad], NOW) == []
        old = dict(items=[bad], lastSuccessfulCheck=f.iso(NOW))
        assert f.protect_digest(old, [], False, f.iso(NOW + STEP), set(), {})[0] == []


def test_inactive_reports_cannot_squeeze_out_new_shipping_gap(monkeypatch):
    shipping = next(feed for feed in f.FEEDS if feed[0] == "Splash247")
    base = "https://www.africanews.com/2026/12/27/"
    pages = {SUDAN: None, shipping: [entry("Shipping", "https://splash247.com/suez/")],
             AFRICA: [entry(title, base + str(i), NOW - i*STEP) for i, title in enumerate([
                 TITLE, "Sudan seeks urgent UN Security Council meeting over Ethiopian military intervention",
                 "Sudanese army says it destroyed RSF military vehicles near Ethiopian border",
                 "Thousands flee escalating fighting in eastern Sudan as UN warns of growing humanitarian risks"])]}
    setup(monkeypatch, pages)
    health = {}
    first = f.merge(f.collect(NOW, health)[0], [], NOW)
    assert len(first) == r.LIMIT
    pages[SUDAN] = [entry("Football", SUDAN_LINK)]
    pages[shipping] = None
    pages[AFRICA] = [entry("Tanker attacked in Red Sea near Yemen", base + "tanker", NOW - 5*STEP)]
    new = f.collect(NOW + STEP, health)[0]
    second = f.merge(new, first, NOW + STEP)
    assert len(second) == r.LIMIT and any(x["recoveryArea"] == "Shipping" for x in second)
    assert not r.scope(r.AFRICANEWS, base + "press", "RSF condemns detention of journalists in Cameroon", ["Sudan"])


def test_ordinary_google_copy_survives_rejected_direct_replacement(monkeypatch):
    monkeypatch.setattr(r, "LIMIT", 1)
    query = ("GN", f.G + "Sudan", "aggregator", None)
    older = "Sudan seeks urgent UN Security Council meeting over Ethiopian military intervention"
    google = dict(entry(older, "https://news.google.com/rss/articles/sudan", NOW - STEP), src=AA[0])
    pages = {SUDAN: None, AA: [entry(link="https://www.aa.com.tr/en/africa/strike/567"),
                                entry(older, "https://www.aa.com.tr/en/africa/sudan/123", NOW - STEP)],
             query: [google]}
    setup(monkeypatch, pages)
    rows, _, _ = f.collect(NOW, {})
    assert len(rows) == 3
    for new, old in [(rows, []), (rows[1:], rows[:1])]:
        result = f.merge(new, old, NOW)
        assert {x["url"] for x in result} == {google["link"], pages[AA][0]["link"]}


def test_mirror_counts_do_not_take_credit_for_general_search(monkeypatch):
    query = ("GN", f.G + "Sudan", "aggregator", None)
    google = dict(entry(link="https://news.google.com/rss/articles/sudan"), src=SUDAN[0],
                  srcUrl="https://sudantribune.com")
    pages = {SUDAN: None, MIRROR: [google], query: [google]}
    setup(monkeypatch, pages)
    health = {}
    rows, _, _ = f.collect(NOW, health)
    [selected] = f.merge(rows, [], NOW)
    assert "recoveryFeed" not in selected
    f.recovery_results(health, [selected], NOW, True)
    route = health[f.feed_key(SUDAN)]["fallback"]
    assert route["candidates"] == 1 and route["wire"] == route["added"] == 0
    pages[query] = []
    rows, _, _ = f.collect(NOW + STEP, health)
    [again] = f.merge(rows, [selected], NOW + STEP)
    assert "recoveryFeed" not in again
