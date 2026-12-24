from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock
from urllib.error import HTTPError

import fetch_feeds as f
from news_evidence import prepare, extract_update

NOW = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
FEED = ("Doha News", "https://dohanews.co/feed/", "regional", "B3")


def test_conditional_request_reuses_snapshot_then_forces_full_parse(monkeypatch):
    response = MagicMock()
    response.__enter__.return_value = response
    response.geturl.return_value = FEED[1]
    response.headers = {"ETag": '"123"'}
    page = b"<rss><channel><item><title>Qatar</title><pubDate>2026-12-12T11:00:00Z</pubDate></item></channel></rss>"
    response.read1.side_effect = [page, b"", page, b""]
    requests = []

    def serve(request, timeout):
        requests.append(request)
        if request.has_header("If-none-match"):
            raise HTTPError(FEED[1], 304, "Not Modified", {}, None)
        return response

    monkeypatch.setattr(f, "FEEDS", [FEED])
    monkeypatch.setattr(f, "open_url", serve)
    health = {}
    for minutes in (0, 15, 60):
        assert f.collect(NOW + timedelta(minutes=minutes), health)[1:] == (1, 1)
        assert health[f.feed_key(FEED)]["unchanged"] == (minutes == 15)
    assert response.read1.call_count == 4
    assert requests[1].get_header("If-none-match") == '"123"'


def test_partial_section_coverage_preserves_distinct_discovery():
    original = {"source": "Doha News", "title": "Qatar announces new budget"}
    copy = dict(original, source="Doha News (via Google News)")
    other = dict(copy, title="Qatar resumes ceasefire talks")
    assert f.prefer_direct([original, copy, other], {"Doha News"}) == [original, other]


def test_nearby_incidents_keep_separate_evidence():
    rows = [dict(title=title, t=f.iso(NOW), source="BBC News", grade="B2", theatre="hormuz",
                 tag="Shipping", url=f"https://bbc.com/{i}") for i, title in enumerate([
        "Tanker struck by unidentified projectile in Strait of Hormuz",
        "Tanker struck by naval mine in Strait of Hormuz",
        "Tanker struck by unknown projectile in Strait of Hormuz"])]
    grouped = f.group_stories(rows)
    f.enrich(grouped, NOW)
    assert rows[0]["eventKey"] == rows[2]["eventKey"] != rows[1]["eventKey"]


def test_shared_blog_deck_fails_closed_and_split_preserves_unique_ids():
    first = dict(url="https://www.newarab.com/news/a", source="The New Arab", eventKey="a",
                 title="Iran shuts schools and offices",
                 summary="Authorities in Iran closed schools and offices for the second time in a week.")
    second = dict(first, url="https://www.newarab.com/news/b", title="Iran shuts schools during shortages")
    assert extract_update(first)[0]
    assert not extract_update(dict(first, contentOnly=True))[0]
    prior = {"key": "a"}
    prepare([first, second], [prior])
    assert all("approvedUpdate" not in r for r in (first, second))
    second["eventKey"] = "b"
    events = [{"key": "b"}, {"key": "a"}]
    prepare([first, second], events, previous_events=[prior])
    assert [e["eventId"] for e in events] == ["b", "a"]
    prepare([first, second], [])
    assert "eventId" not in first and "evidenceRevision" not in second


def test_short_report_joins_on_shared_facility_actor_and_toll_only():
    def group(title):
        return {"identity": None, "toks": f.title_tokens(title), "countries": {"YE"},
                "members": [{"_ts": NOW, "title": title, "_toks": f.title_tokens(title),
                             "countries": ["YE"], "entities": ["Houthis"], "theatre": "redsea"}]}

    def merge_count(other):
        a = group("Houthi news agency reports 55 killed in Yemen strike")
        a["toks"] |= {"prison"}  # another report in the first group names the facility
        return len(f._join_split_clusters([a, group(other)], lambda *args, **kwargs: 0))

    assert merge_count("Houthis say 55 killed in prison strike") == 1
    assert merge_count("Houthis say 55 killed in hospital strike") == 2
    assert merge_count("Houthis say 35 killed in prison strike") == 2


def test_digest_pairs():
    import json
    from benchmark_digest import grouped, FIXTURE
    for a,b,expected in json.loads(FIXTURE.read_text()):
        assert grouped(a,b) == expected, (a,b)


def test_copy_without_wire_credit_does_not_confirm_itself():
    base = dict(title="Oman confirms expansion of gas exports", t=f.iso(NOW), grade="B2",
                label="regional", theatre="gulf", tag="Energy",
                summary="The ministry said deliveries would start next summer after the new processing site opens in June.")
    rows = [dict(base, source=name, url=f"https://example.org/{i}") for i,name in enumerate(["One","Two"])]
    event, = f.enrich(f.group_stories(rows), NOW)
    assert event["evidence"]["independentCount"] == 1
    assert event["evidence"]["outlets"] == 2
    assert event["evidence"]["status"] == "reported"
    assert len(event["items"]) == 2
    assert event["phase"] == "developing"


def test_unusable_feed_dates_are_diagnosed(monkeypatch):
    entries = [{"title":"Qatar", "date":""}, {"title":"Oman","date":"2099-01-01T00:00:00Z"}]
    monkeypatch.setattr(f,"FEEDS",[FEED])
    monkeypatch.setattr(f,"get",lambda feed,cache:(feed,entries,""))
    health = {}
    f.collect(NOW,health)
    assert health[f.feed_key(FEED)]["status"] == "all-undated"
    assert health[f.feed_key(FEED)]["invalidDates"] == 2


def test_brief_uses_approved_text_once_and_checks_actual_citations():
    from ai_drafts import brief_sources, grounded_point
    base = dict(title="Oman confirms gas agreement", source="Reuters", t=f.iso(NOW),
                url="https://example.org/a", eventKey="abc", summary="Unrelated raw feed text.")
    other = dict(base, url="https://example.org/b", sourceId="a", sourceVersion="v",
                 approvedUpdate=dict(sourceVersion="v", sourceId="a", kind="publisher-excerpt",
                                     version=2, text="Oman plans 12 deliveries."))
    live = dict(base, url="https://example.org/live", title="Live updates: Oman", eventKey="live")
    sources = brief_sources({"items":[base,other,live]}, {}, NOW)
    assert len(sources) == 1 and sources[0]["note"] == "Oman plans 12 deliveries."
    assert grounded_point("Oman plans 12 deliveries.", [1], sources)
    assert not grounded_point("Oman plans 120 deliveries.", [1], sources)
    assert not grounded_point("Oman and Qatar plan 12 deliveries.", [1], sources)
    other["sourceVersion"]="changed"
    assert not brief_sources({"items":[other]}, {}, NOW)[0]["note"]


def test_rolling_publication_retains_peak_and_first_observation():
    row = dict(url="https://example.org/news", title="Oman", eventKey="one")
    old = dict(key="one", score=7, firstSeenAt="2026-12-11T12:00:00Z")
    prepare([row], [old])
    new = dict(key="one", score=4, firstSeenAt="2026-12-12T12:00:00Z")
    prepare([row], [new], previous_events=[old])
    assert new["peakScore"] == 7 and new["firstSeenAt"] == old["firstSeenAt"]


def test_reported_statement_keeps_speaker_even_with_multiple_publishers():
    row = dict(title="Agreement is under discussion, Ministry confirms", source="Reuters", grade="B2")
    evidence = f.evidence_of([row,dict(row,source="BBC News")], row, 2)
    assert evidence["status"] == "attributed" and evidence["speaker"] == "Ministry"
    uncertain = dict(row,title="Negotiations reportedly resume in Geneva")
    assert f.evidence_of([uncertain], uncertain, 2)["status"] == "reported"


def test_rolling_counts_and_changed_subjects():
    from digest_quality import conflict
    assert conflict("Tanker delayed outside port", "Two tankers delayed outside port")
    assert not conflict("2 oil tankers delayed", "Two tankers delayed outside port")
    assert conflict("Agency reports 90 operations", "Agency reports 130 operations")
    assert not conflict("Storm leaves 10 injured", "Storm leaves 12 injured")


def test_qualified_claims_cannot_be_upgraded_by_brief():
    from ai_drafts import grounded_point, valid_brief
    sources = [{"title":"Oman reportedly signs agreement", "publisher":"Example","url":"https://example.org/news"}]
    assert not grounded_point("Oman signs agreement.",[1],sources)
    point = {"t":"Oman reportedly signs agreement.", "s":[1]}
    result = valid_brief({"bottomLine":"A different uncited claim.",
                          "sections":[{"h":"Regional", "points":[point]*3}]}, sources)
    assert result["bottomLine"] == point["t"] and result["leadRefs"] == [0]


def test_fallback_rejects_held_or_mixed_revisions():
    from ai_drafts import wire_fallback
    rows = [dict(url=f"https://apnews.com/{i}",source="Associated Press",t=f.iso(NOW),eventKey=str(i),
                 title=f"{place} election commission extends voter registration",
                 summary=f"{place} election commission extended voter registration through Sunday after requests from local councils.")
            for i,place in enumerate(("Libya","Egypt","Tunisia"))]
    events = [{"key":r["eventKey"]} for r in rows]
    prepare(rows, events)
    feed = {"items":rows, "events":events}
    assert len(wire_fallback(feed, NOW, set())["sources"]) == 3
    assert wire_fallback(feed, NOW, {rows[0]["url"]}) is None
    rows[0]["evidenceRevision"]="wrong"
    assert wire_fallback(feed, NOW, set()) is None


def test_large_batch_does_not_lose_matches_across_machine_word_boundaries():
    rows = [dict(title=f"Repeated report on topic{i} subject{i} event{i}",
                 source="First", t=f.iso(NOW), url=f"https://example.org/{i}",
                 theatre="gulf", label="regional", grade="B2") for i in range(170)]
    for i in (0, 63, 64, 127, 128, 169):
        rows.append(dict(rows[i],url=f"https://example.org/copy{i}",source="Second"))
    groups = f.cluster_events(f.group_stories(rows))
    assert len(groups) == 170
    assert sum(len(g["members"]) == 2 for g in groups) == 6


def test_news_context_conflicts_do_not_bridge_via_generic_reports():
    from digest_quality import conflict
    assert conflict("Ministry wants more ships through the canal", "Ship hit in the canal")
    assert conflict("Union warns of strikes at port", "Union reports strikes at port")
    assert conflict("Tanker carrying 12 Indian crew members", "Tanker carrying 19 Indian sailors")
    assert not conflict("Tanker carrying 19 Indian crew members", "Tanker had 19 Indian sailors aboard")


def test_competing_shipping_reports_stay_separate():
    titles = [
        "US wants more oil tankers through Strait of Hormuz",
        "Oil tanker carrying 19 Indian crew members targeted in Strait of Hormuz: India",
        "Tanker hit in Hormuz had 19 Indian sailors aboard, ministry says",
        "Tanker hit in Hormuz had 12 Indian sailors aboard, ministry says",
    ]
    rows = [dict(title=title, t=f.iso(NOW), grade="B3", source=str(i), url=f"https://example.org/{i}",
                 theatre="hormuz", tag="Shipping", countries=["IN"]) for i, title in enumerate(titles)]
    f.cluster_events(rows)
    a, b, c, d = [row["eventKey"] for row in rows]
    assert b == c and len({a, b, d}) == 3


def test_projectile_reports_split_by_incident_location_despite_shared_country_tags():
    titles = [
        "Tanker hit by unidentified projectile off Iraq, UKMTO reports",
        "Tanker hit by unidentified projectile at Saudi Arabia’s Jazan oil terminal, UKMTO reports",
        "Tanker hit by unidentified projectile off UAE coast, UKMTO reports",
        "Tanker hit by unidentified projectile off Iraq’s Faw, UKMTO reports",
    ]
    rows = [dict(title=title, t=f.iso(NOW), grade="B3", source="Same outlet",
                 url=f"https://example.org/{i}", theatre="hormuz", tag="Shipping",
                 countries=["GB", "IQ", "AE", "SA"]) for i, title in enumerate(titles)]
    grouped = f.group_stories(rows)
    assert all(row in grouped for row in rows[:3])
    f.cluster_events(grouped)
    assert len({row["eventKey"] for row in grouped}) == 3
    if rows[3] in grouped:
        assert rows[3]["eventKey"] == rows[0]["eventKey"]

    # A retained story ID or an unlocated report must not bridge conflicting locations.
    for row in rows:
        row["story"] = "old-story"
    rows.insert(1, dict(rows[0], title="Tanker hit by unidentified projectile, UKMTO reports",
                        url="https://example.org/unlocated"))
    f.cluster_events(rows)
    assert len({row["eventKey"] for row in rows if row["url"].endswith(("/0", "/1", "/2"))}) == 3


def test_event_synonyms_are_contextual():
    assert "prison" in f.event_tokens("Detention facility in Yemen")
    assert "prison" not in f.event_tokens("Court extends detention of opposition leader")
    assert "crew" not in f.event_tokens("Sailor wins marathon in Jordan")


def test_conditional_fetch_requires_retained_regional_source(monkeypatch):
    monkeypatch.setattr(f, "FEEDS", [FEED])
    key = f.feed_key(FEED)
    health = {key: {"candidates": 5, "status": "ok", "validator": {"ETag": "v1"}}}
    f.invalidate_missing_publishers(health, [{"source": FEED[0]}])
    assert health[key]["validator"]["ETag"] == "v1"
    f.invalidate_missing_publishers(health, [{"source": FEED[0] + " (via Google News)"}])
    assert "validator" not in health[key]
    health[key].update(validator={"ETag": "v2"}, candidates=0)
    f.invalidate_missing_publishers(health, [])
    assert health[key]["validator"]["ETag"] == "v2"


def test_survivor_features_are_not_new_incidents():
    for title in ["Survivors tell stories in Beirut theatre", "At the theater, survivors recount the blasts",
                  "Documentary looks back at the Beirut explosion"]:
        assert not f.digest_eligible({"title": title})
        assert f.severity_of(title, "Hundreds killed in the original incident") <= 2
    assert f.digest_eligible({"title": "Beirut theatre evacuated after explosion"})
    assert f.digest_eligible({"title": "Survivors tell their stories as rescue operations continue"})


def test_shared_provider_outage_stops_fanout_without_losing_direct_feeds(monkeypatch):
    feeds = [("GN", f.G + str(i), "aggregator", None) for i in range(10)]
    monkeypatch.setattr(f, "FEEDS", [*feeds, FEED])
    hits = []
    def outage(feed, cache):
        hits.append(feed)
        return (feed, [], "") if feed == FEED else (feed, None, "<HTTPError 503: 'Service Unavailable'>")
    monkeypatch.setattr(f, "get", outage)
    health = {}
    _, reached, tried = f.collect(NOW, health)
    assert (reached, tried) == (1, 5)
    assert len(hits) == 5 and FEED in hits
    skipped = [h for h in health.values() if h["status"] == "deferred"]
    assert len(skipped) == 6 and all(not h.get("fails") for h in skipped)
    monkeypatch.setattr(f, "get", lambda feed, cache: (feed, [], ""))
    _, reached, tried = f.collect(NOW + timedelta(minutes=15), health)
    assert reached == tried == 11
    assert all(h["status"] == "empty" for h in health.values())


def test_matched_variants_preserve_publisher_wording_and_review_boundaries():
    row = dict(title="Protest against Israel’s new government leads to arrests in Tel Aviv",
               url="https://www.aljazeera.com/news/local",
               summary="Israeli police arrested protesters in Tel Aviv opposing the new government during a weekend demonstration.")
    assert extract_update(row)[0] == row["summary"]
    assert not extract_update(dict(row, summary=row["summary"].replace("arrested", "never arrested")))[0]
    assert not extract_update(dict(row, title=row["title"] + " on 13th day"))[0]
    assert not extract_update(dict(row, title="Israeli rallies over regional trade policy"))[0]
    assert not extract_update(dict(row, title="Israel rallies protesters",
                                   summary="Israeli police rallied a protester during a local demonstration."))[0]


def test_digest_snippet_uses_longer_clean_field_without_replacing_evidence():
    text = "Jordan and Egypt are expanding economic cooperation through new port agreements."
    for body in (f'<rss xmlns:content="urn:rss"><item><description>Short</description><content:encoded><![CDATA[<p>{text}</p>]]></content:encoded></item></rss>',
                 f'<feed><entry><summary>Short</summary><content>&lt;p&gt;{text}&lt;/p&gt;</content></entry></feed>'):
        [row] = f.parse(body.encode())
        assert row["snippet"] == text and row["desc"] == "Short"
    assert not f.feed_snippet(text.upper(), text)
    assert not f.feed_snippet("News", "Short")
    assert len(f.feed_snippet("News", text * 10)) == 400


def test_preview_separate_from_updates_and_withdrawals():
    from news_evidence import publisher_previews
    row = dict(title="Jordan and Egypt expand port cooperation", sourceId="id", sourceVersion="v",
               url="https://example.org/report", snippet="Jordan and Egypt are expanding economic cooperation through new port agreements.")
    assert publisher_previews([row], set())["id"] == ["v", row["title"], row["snippet"]]
    assert not publisher_previews([row], {row["url"]})
    for changes in (dict(approvedUpdate={"kind":"reviewed-claim"}), dict(label="aggregator"),
                    dict(url="https://example.org/live/1"), dict(contentOnly=True),
                    dict(snippet="European leaders discussed the proposed agreement during a summit."),
                    dict(snippet=row["snippet"] * 3 + " but this was denied.")):
        assert not publisher_previews([dict(row, **changes)], set())
    assert not publisher_previews([row, dict(row, title="Another story")], set())


def test_a_republished_headline_is_not_a_second_newsroom():
    from digest_quality import independent_sources
    count = lambda *titles: len(independent_sources([{"source": f"Outlet {i}", "title": t} for i, t in enumerate(titles)]))
    assert count("Gulf bourses end mixed as shipping risks weigh", "Mideast Stocks: Gulf bourses end mixed as shipping risks weigh") == 1
    assert count("Qatar's Nakilat assesses damage after an LNG tanker hit in Gulf",
                 "Qatar's Nakilat assesses damage after an LNG tanker was hit in Gulf") == 1
    assert count("Israeli strikes kill 5 people in southern Gaza overnight, medics say",
                 "Israeli strikes kill 9 people in southern Gaza overnight, medics say") == 2
    assert count("Two oil tankers attacked off Basra port amid Iraq tensions", "Two oil tankers attacked off Iraq's Basra port") == 2


def test_ukmto_notices_are_filed_by_place_and_kept_apart():
    place = lambda where: f.classify_theatre(f"UKMTO #260 · Attack · {where}", "")
    assert [place(w) for w in ("Southern Red Sea", "Gulf of Aden", "Gulf of Oman", "Northern Arabian Gulf")] == ["redsea", "redsea", "hormuz", "hormuz"]
    assert f.classify_theatre("Ship attacked, UKMTO says", "") == "hormuz"
    assert f.conflict("UKMTO #259 · Attack · Northern Arabian Gulf", "UKMTO #264 · Attack · Northern Arabian Gulf")
    assert not f.conflict("UKMTO #259 · Attack · Northern Arabian Gulf", "UKMTO #259 · Attack · Northern Arabian Gulf")


def test_match_reports_are_not_strikes():
    assert f.sports_feature("Football: Ronaldo strikes as Al Nassr win Saudi Super Cup")
    assert f.sports_feature("Al-Hilal thrashes Al-Riyadh to seize outright Saudi Pro League lead")
    for title in ("Football: 12 killed in stampede outside Baghdad stadium", "MSF condemns deadly drone attack on Sudan market, football pitch",
                  "Arab League condemns strikes on Kuwait"):
        assert not f.sports_feature(title)
