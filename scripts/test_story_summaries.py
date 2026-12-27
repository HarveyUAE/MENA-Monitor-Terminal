import json
from datetime import datetime, timedelta, timezone

import story_summaries as s

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def test_maritime_summary_cannot_describe_a_different_incident():
    iraq = "Tanker struck by unknown projectiles off coast of Iraq, UKMTO announces"
    uae = "Tanker catches fire after projectile strike off UAE coast"
    wrong = ("An LNG tanker was also struck by an unknown projectile on its port side "
             "seven nautical miles southeast of Khor Fakkan in the United Arab Emirates.")
    right = ("A tanker was struck by unknown projectiles near Faw, prompting the maritime "
             "authority to warn merchant vessels to proceed with caution.")
    rows = [row(iraq, "https://example.org/iraq", text=wrong),
            row(uae, "https://example.org/uae", text=wrong)]
    feed = {"items": rows, "events": [{"key": "k1", "title": iraq}]}
    assert not s.build(feed, now=NOW, limit=0)["stories"]
    stale = {"stories": {"k1": s.entry(rows[0], wrong, "publisher")}}
    assert s.attach(feed, stale) == 0
    rows[0]["summary"] = right
    assert s.build(feed, now=NOW, limit=0)["stories"]["k1"]["text"] == right


def row(title, url, key="k1", source="The National", text="", label="regional", grade="B2", t="2026-12-14T10:00:00Z", **extra):
    out = {"title": title, "url": url, "eventKey": key, "source": source, "label": label, "grade": grade, "t": t}
    if text:
        out["summary"] = text
    out.update(extra)
    return out


def page(description, og=True):
    prop = 'property="og:description"' if og else 'name="description"'
    return f'<html><head><title>x</title><meta {prop} content="{description}"></head><body>body</body></html>'


def no_fetch(url):
    raise AssertionError(f"unexpected fetch of {url}")


def test_clean_lede_strips_dateline_and_clipped_word():
    text = ("[Beirut – Protesters affiliated with Hezbollah blocked roads near the Central Bank of Lebanon "
            "and the Ministry of Interior on Monday, expandin")
    assert s.clean_lede(text) == ("Protesters affiliated with Hezbollah blocked roads near the Central Bank of Lebanon "
                                  "and the Ministry of Interior on Monday…")


def test_clean_lede_keeps_complete_sentences_and_drops_markup():
    text = "<p>Abu Dhabi: The UAE&#39;s central bank kept its base rate unchanged on Thursday. The decision follows the Fed.</p> Read more"
    assert s.clean_lede(text) == "The UAE's central bank kept its base rate unchanged on Thursday. The decision follows the Fed."


def test_clean_lede_cuts_back_to_last_sentence_when_clipped():
    text = ("Saudi Arabia and Oman agreed on Sunday to open a second border crossing between the two countries. "
            "Officials said the crossing would ease freight traffic and cut journey times for ...")
    assert s.clean_lede(text) == "Saudi Arabia and Oman agreed on Sunday to open a second border crossing between the two countries."


def test_clean_lede_rejects_headline_repeats_boilerplate_and_short_text():
    title = "Kuwait's air defences repel drone attacks"
    assert s.clean_lede("Kuwait's air defences repel drone attacks, the army says today", title) == ""
    assert s.clean_lede("Subscribe to our newsletter for the latest updates from the Gulf region every day.") == ""
    assert s.clean_lede("Too short to help.") == ""


def test_our_own_cut_never_drops_a_qualifier():
    text = ("Officials in Gaza said the strike hit a school sheltering families in the north of the enclave on Monday "
            "morning, killing at least twelve people and wounding many more who had gathered there after the latest "
            "evacuation orders were issued across the area by the army, which later said the target was a militant "
            "command post hidden inside, a claim denied by local officials")
    assert s.clean_lede(text) == ""


def test_page_description_prefers_open_graph():
    html_text = ('<head><meta name="description" content="Site blurb"><meta content="The story itself" '
                 'property="og:description"></head>')
    assert s.page_description(html_text) == "The story itself"
    assert s.page_description('<head><meta name="description" content="Only this"></head>') == "Only this"
    assert s.page_description("<head></head>") == ""


def test_feed_text_is_used_first_and_attributed():
    feed = {"items": [
        row("Oman opens second border crossing with Saudi Arabia", "https://example.com/a", source="Times of Oman",
            text="Oman and Saudi Arabia opened a second border crossing on Sunday to ease freight traffic between the two."),
        row("Oman, Saudi open new crossing", "https://news.google.com/rss/articles/XYZ", source="Reuters (via Google News)"),
    ], "events": [{"key": "k1", "title": "Oman opens second border crossing with Saudi Arabia"}]}
    doc = s.build(feed, fetch=no_fetch, now=NOW)
    story = doc["stories"]["k1"]
    assert story["kind"] == "publisher" and story["publisher"] == "Times of Oman"
    assert story["url"] == "https://example.com/a"
    assert story["text"].startswith("Oman and Saudi Arabia opened")


def test_article_page_fills_google_news_rows_and_is_cached():
    gid = "CBMiABC"
    feed = {"items": [row("Qatar signs LNG supply deal with Japan's JERA", f"https://news.google.com/rss/articles/{gid}?oc=5",
                          source="Reuters (via Google News)")],
            "events": [], "googleLinks": {gid: "https://www.reuters.com/business/energy/qatar-jera/"}}
    calls = []

    def fetch(url):
        calls.append(url)
        return page("QatarEnergy signed a 15-year deal to supply liquefied natural gas to Japan's JERA from 2028, the companies said.")
    doc = s.build(feed, fetch=fetch, now=NOW)
    assert calls == ["https://www.reuters.com/business/energy/qatar-jera/"]
    assert doc["stories"]["k1"]["kind"] == "article"
    assert doc["stories"]["k1"]["publisher"] == "Reuters"
    assert "15-year deal" in doc["stories"]["k1"]["text"]
    # The next run reads the cache and fetches nothing.
    again = s.build(feed, json.loads(json.dumps(doc)), fetch=no_fetch, now=NOW + timedelta(minutes=15))
    assert again["stories"]["k1"] == doc["stories"]["k1"]


def test_failed_page_is_not_retried_until_later():
    feed = {"items": [row("Bahrain court jails eight over Iran-linked cell", "https://example.org/bh")], "events": []}
    first = s.build(feed, fetch=lambda url: (_ for _ in ()).throw(OSError("down")), now=NOW)
    assert first["stories"] == {} and "https://example.org/bh" in first["pages"]
    assert s.build(feed, first, fetch=no_fetch, now=NOW + timedelta(hours=1))["stories"] == {}
    later = s.build(feed, first, fetch=lambda url: page("A Bahraini court jailed eight men on Monday over what prosecutors "
                                                         "called an Iran-linked cell, state media reported."),
                    now=NOW + timedelta(hours=13))
    assert later["stories"]["k1"]["kind"] == "article"


def test_one_blurb_on_many_pages_is_treated_as_the_site_description():
    feed = {"items": [
        row("Iraq budget passes parliament", "https://site.example/a", key="a"),
        row("Iraq oil exports rise in November", "https://site.example/b", key="b"),
    ], "events": []}
    doc = s.build(feed, fetch=lambda url: page("Iraq news, business and analysis from our newsroom in Baghdad every day."), now=NOW)
    assert doc["stories"] == {}


def test_unrelated_description_is_rejected():
    feed = {"items": [row("Yemen's Houthis claim strike on tanker in Red Sea", "https://example.net/y")], "events": []}
    doc = s.build(feed, fetch=lambda url: page("Read the latest sports, weather and entertainment from across the country today."),
                  now=NOW)
    assert doc["stories"] == {}


def test_excluded_and_live_pages_are_skipped():
    feed = {"items": [
        row("Withheld story about Kuwait", "https://example.com/withheld", key="w",
            text="Kuwait's interior ministry said it had arrested a cell planning attacks on oil facilities."),
        row("Gaza live updates", "https://example.com/live-blog/gaza", key="l"),
    ], "events": []}
    doc = s.build(feed, fetch=no_fetch, now=NOW, excluded={"https://example.com/withheld"})
    assert doc["stories"] == {}


def test_fetch_limit_bounds_page_reads():
    items = [row(f"Story number {n} about Gulf shipping lanes", f"https://example.com/{n}", key=f"k{n}") for n in range(40)]
    calls = []
    s.build({"items": items, "events": []}, fetch=lambda url: calls.append(url) or "", now=NOW, limit=5)
    assert len(calls) == 5


def test_state_media_summary_carries_a_note():
    feed = {"items": [row("Iran's foreign minister visits Tripoli", "https://irna.example/x", source="IRNA", label="state",
                          text="Iran's foreign minister arrived in Tripoli on Sunday for talks on trade and security with Libyan officials.")],
            "events": []}
    assert s.build(feed, fetch=no_fetch, now=NOW)["stories"]["k1"]["note"] == "state media"


def test_held_news_publishes_no_summaries(tmp_path):
    feed = {"items": [row("Oman opens second border crossing", "https://example.com/a",
                          text="Oman and Saudi Arabia opened a second border crossing on Sunday to ease freight traffic.")],
            "events": []}
    path = tmp_path / "summaries.json"
    s.refresh(feed, path, held=True, fetch=no_fetch, now=NOW)
    assert json.loads(path.read_text())["stories"] == {}
    s.refresh(feed, path, fetch=no_fetch, now=NOW)
    assert "k1" in json.loads(path.read_text())["stories"]


def test_page_reads_are_spread_across_sites():
    items = [row(f"Story number {n} about Gulf shipping lanes", f"https://busy.example/{n}", key=f"b{n}", t=f"2026-12-14T11:{n:02d}:00Z") for n in range(12)]
    items += [row(f"Other story {n} about Red Sea routes", f"https://quiet.example/{n}", key=f"q{n}", t="2026-12-14T09:00:00Z") for n in range(3)]
    calls = []
    s.build({"items": items, "events": []}, fetch=lambda url: calls.append(url) or "", now=NOW, limit=60, per_host=4)
    hosts = [url.split("/")[2] for url in calls]
    assert hosts.count("busy.example") == 4 and hosts.count("quiet.example") == 3
    # The newest stories on the busy site are the ones read.
    assert {url.rsplit("/", 1)[1] for url in calls if "busy" in url} == {"11", "10", "9", "8"}


def test_pages_not_started_within_the_budget_wait_for_the_next_run():
    items = [row(f"Story number {n} about Gulf shipping lanes", f"https://site{n}.example/a", key=f"k{n}") for n in range(6)]
    ticks = iter([0, 0, 0, 100, 100, 100, 100])
    calls = []
    doc = s.build({"items": items, "events": []}, fetch=lambda url: calls.append(url) or "", now=NOW,
                  budget=10, clock=lambda: next(ticks, 100))
    # The first reads ran and are cached as tried; the rest are not cached, so the next run tries them.
    assert len(calls) == 2
    assert set(doc["pages"]) == set(calls)


def test_summary_carries_report_time_and_tidies_space_before_punctuation():
    feed = {"items": [
        row("UAE condemns renewed attack on Kuwait", "https://example.com/k", t="2026-12-14T09:30:00Z",
            text="Abu Dhabi: The UAE has condemned the renewed hostile attack targeting the State of Kuwait , using drones , in a statement."),
    ], "events": [{"key": "k1", "title": "UAE condemns renewed attack on Kuwait"}]}
    story = s.build(feed, fetch=no_fetch, now=NOW)["stories"]["k1"]
    assert story["t"] == "2026-12-14T09:30:00Z"
    assert "Kuwait, using drones, in" in story["text"] and " ," not in story["text"]


def test_live_blog_promotion_removed_before_alignment():
    text = "Oman and Saudi Arabia opened a border crossing on Sunday to ease freight traffic between the two countries."
    assert s.clean_lede("Follow our live blog for the latest updates. " + text) == text


def test_replaced_headline_does_not_reuse_article_text():
    url = "https://example.org/bh"
    feed = {"items": [row("Bahrain court jails eight over Iran-linked cell", url)], "events": []}
    first = s.build(feed, fetch=lambda _: page("A Bahraini court jailed eight men on Monday over what prosecutors called an Iran-linked cell, state media reported."), now=NOW)
    assert first["stories"]
    feed["items"][0]["title"] = "Bahrain court overturns convictions in Iran-linked cell case"
    calls = []
    later = s.build(feed, first, fetch=lambda u: calls.append(u) or "", now=NOW + timedelta(minutes=10))
    assert calls == [url] and not later["stories"]


def test_matching_article_lede_replaces_repeated_headline_and_is_cached():
    title = "Oman opens border crossing with Saudi Arabia"
    text = "Oman and Saudi Arabia opened a second border crossing on Sunday to ease freight traffic between the two."
    feed = {"items": [row(title, "https://example.com/a")], "events": [{"key": "k1"}]}
    html = page(title) + f"<h1>{title}</h1><p>By staff</p><p>{text}</p>"
    doc = s.build(feed, fetch=lambda url: html, now=NOW)
    assert doc["stories"]["k1"]["text"] == text
    assert s.build(feed, doc, fetch=no_fetch, now=NOW)["stories"] == doc["stories"]
    assert not s.article_excerpt(html, "Oman shuts border crossing with Saudi Arabia")
    assert not s.article_excerpt(f"<script>{html}</script>", title)
    assert not s.article_excerpt(html.replace(text, text[:-1] + "..."), title)
    unrelated = "Foreign ministers met on Tuesday to review new travel rules for visitors from Oman."
    assert not s.article_excerpt(html.replace(text, unrelated) + f"<p>{text}</p>", title)


def test_listed_story_gets_priority_and_earlier_retry_within_budget():
    feed = {"items": [row("Oman opens border crossing", "https://example.com/old", t="2026-12-14T07:00:00Z"),
                      row("Qatar expands exports", "https://example.com/new", key="other")],
            "events": [{"key": "k1"}]}
    first = s.build(feed, fetch=lambda url: "", now=NOW)
    calls = []
    s.build(feed, first, fetch=lambda url: calls.append(url) or "", now=NOW + timedelta(hours=1), limit=1)
    assert calls == ["https://example.com/old"]
    calls.clear()
    s.build(feed, fetch=lambda url: calls.append(url) or "", now=NOW, limit=1)
    assert calls == ["https://example.com/old"]


def test_clean_lede_strips_bracketed_live_blog_rejects_promos_and_trims_dangling_words():
    body = "Oil tankers rerouted around the Gulf of Oman after warnings from maritime authorities on Tuesday."
    assert s.clean_lede("[Follow Khaleej Times live blog for the latest updates as conflict escalates since February 28]. " + body) == body
    assert s.clean_lede("Today on Trending Middle East: our correspondents break down oil prices and Gulf diplomacy.") == ""
    assert s.clean_lede("As tensions rise across the region, here are six key issues to watch in Gulf energy markets this week.") == ""
    clipped = ("Commercial shippers operating across the southern Red Sea reported higher war-risk premiums "
               "on Tuesday after maritime advisories warned of renewed attacks targeting tankers raising fears of ...")
    cleaned = s.clean_lede(clipped)
    assert cleaned.endswith("…")
    assert not cleaned.endswith((" of…", " to…", " in…", " the…", " a…"))


def test_a_revised_source_cannot_serve_cached_copy_under_the_same_headline():
    title = "Qatar signs LNG supply deal with Japan's JERA"
    item = row(title, "https://www.reuters.com/business/energy/qatar-jera/", source="Reuters", sourceVersion="v1")
    feed = {"items":[item],"events":[{"key":"k1","title":title}]}
    text = "QatarEnergy signed a 15-year deal to supply liquefied natural gas to Japan's JERA from 2028, the companies said."
    old = s.build(feed, fetch=lambda _:page(text), now=NOW)
    assert s.attach(feed,old) == 1
    legacy = {**old, "pages": {url: {k:v for k,v in page.items() if k != "sourceVersion"}
                               for url,page in old["pages"].items()}}
    prior = {"items": [dict(item)]}
    migrated = s.build(feed, legacy, now=NOW, limit=0, previous_feed=prior)
    assert migrated["stories"]["k1"]["sourceVersion"] == "v1"
    item["sourceVersion"] = "v2"
    assert not s.build(feed, legacy, now=NOW, limit=0, previous_feed=prior)["stories"]
    assert s.attach(feed,old) == 0
    assert not s.build(feed, old, now=NOW, limit=0)["stories"]
    fresh = s.build(feed, old, now=NOW, fetch=lambda _:page(text.replace("15-year","20-year")))
    assert "20-year" in fresh["stories"]["k1"]["text"]


def test_prior_summary_cannot_follow_a_report_now_classified_as_related():
    title = "QatarEnergy agrees to supply LNG to Japan"
    item = row(title, "https://www.reuters.com/business/energy/qatar-jera/", source="Reuters")
    item["claimRole"] = "related"
    text = "QatarEnergy signed a 15-year deal to supply liquefied natural gas to Japan's JERA from 2028, the companies said."
    feed = {"items":[item],"events":[{"key":"k1","title":title}]}
    assert not s.build(feed, fetch=lambda _:page(text), now=NOW)["stories"]
    prior = {"stories":{"k1":s.entry(item, text, "article")}}
    assert not s.attach(feed,prior)


def test_drop_cms_submission_metadata_from_cached_descriptions():
    assert not s.clean_lede("Sudan's army says fighting continues. Submitted by MEE staff on Sun, 12/27/2026 - 11:19")
