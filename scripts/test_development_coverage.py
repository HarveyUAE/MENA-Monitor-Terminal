from datetime import datetime, timedelta, timezone
import json
import development_coverage as d
import fetch_feeds as wire

NOW = datetime(2026, 12, 27, 15, tzinfo=timezone.utc)
TITLE = "Houthi strike kills seven at Yemen school shelter"
PUBLISHER = "Dawn"
LINK = "https://www.dawn.com/news/123"


def clock(minutes):
    return wire.iso(NOW + timedelta(minutes=minutes))


def story(title=TITLE, link=LINK, minutes=-60):
    return dict(title=title, link=link, date=clock(minutes))


def edition(minutes, title=None, link=LINK, role=None):
    row = dict(title=title or "Unrelated", url=link if title else LINK+"4", t=clock(-120),
               firstSeenAt=clock(-120), eventKey="a", eventId="event", claimRole=role)
    event = dict(key="a", eventId="event", title=title, items=[link])
    feed = dict(lastSuccessfulCheck=clock(minutes), coverage={"state":"fresh"}, items=[row], events=[event])
    return feed, dict(lastSuccessfulCheck=clock(minutes), rows=[dict(id="event", title=title)])


def replay(editions, reference=None):
    panel = {PUBLISHER:[reference or story()]}
    result = d.compare(panel, d.index(editions, NOW), NOW)
    assert TITLE not in json.dumps(result) and LINK not in json.dumps(result)
    return result["details"][0]


def test_watch_first_published_edition_not_first_seen_url_or_reentry():
    rows = [edition(-75, "Earlier item"), edition(-45, TITLE), edition(-30), edition(0, TITLE)]
    result = replay(reversed(rows))
    assert result["state"] == "same-report" and result["stage"] == "top"
    assert result["minutes"] == 15
    rows[1][1]["lastSuccessfulCheck"] = clock(-46)
    rows[3][0]["items"][0]["claimRole"] = "related"
    assert replay(rows)["stage"] == "ranked-top-unknown"
    rows[1][0]["items"][0]["claimRole"] = "reacts"
    assert replay(rows)["stage"] == "wire"


def test_no_credit_for_ambiguous_similar_titles_or_nearby_incidents():
    def check(title):
        return replay([edition(-75), edition(-30, title, LINK+"5"), edition(0)])
    assert check("Houthis: 11 killed in Saudi strike in Yemen")["state"] == "no-match"
    result = check("Houthi strike kills seven at school shelter in northern Yemen")
    assert result["state"] == "review-candidate" and "minutes" not in result
    assert check(TITLE)["state"] == "same-headline"


def test_timing_censored_and_missing_history_never_become_misses():
    assert replay([edition(-90, TITLE), edition(-45), edition(0)])["state"] == "same-report"
    assert "minutes" not in replay([edition(-90, TITLE), edition(-45), edition(0)])
    assert replay([edition(-100), edition(-75, TITLE), edition(-45), edition(0)])["minutes"] == -15
    assert replay([edition(-75), edition(-45), edition(0)])["state"] == "no-match"
    assert replay([edition(-75), edition(-45), edition(0)], story(minutes=-10))["state"] == "pending"
    for rows in [[edition(-30), edition(0)], [edition(-75), edition(-29), edition(0)],
                 [edition(-75), edition(-60), edition(0)], [edition(-75), edition(-34), edition(-20)]]:
        assert replay(rows)["state"] == "incomplete"
    for patch in (dict(coverage={"state":"fresh","servedStale":True}), dict(curatedOnly=True),
                  dict(coverage={"state":"partial"}), dict(heldTitleKeys=["redacted"])):
        middle = edition(-45, TITLE)
        middle[0].update(patch)
        assert replay([edition(-75), middle, edition(0)])["state"] == "incomplete"


def test_publisher_sampling_is_bounded_by_time_host_and_title():
    health, refs = d.references({PUBLISHER: [story(), story(link=LINK+"8"), story("Weather in Cairo"),
        story("Explosion kills eight in Berlin"), story(link="https://wrong.test/123"),
        story(minutes=10), story(minutes=-1300), dict(story(), date="undated")]}, NOW)
    assert len(refs) == 1 and health[PUBLISHER] == "ok"
    assert health["DW"] == "unavailable"
    assert not set(d.PANEL.values()) & {f[1] for f in wire.FEEDS}


def test_control_excludes_pre_monitoring_and_distinguishes_new_title():
    name = "Sudan Tribune"
    link = "https://sudantribune.com/article/322794"
    entries = {name:[story(link=link)]}
    editions = [edition(-75), edition(-30, "New headline", link), edition(0)]
    def evaluate():
        return d.compare(entries, d.index(editions, NOW), NOW, control=True)["details"][0]
    assert evaluate()["state"] == "pre-monitoring"
    editions[0][0]["health"] = {wire.feed_key((name, d.CONTROLS[name])): {"name": name}}
    assert evaluate()["state"] == "changed-title"
    assert "minutes" not in evaluate()


def test_moderation_skips_all_capture_and_history(monkeypatch):
    monkeypatch.setattr(wire, "held_news_urls", lambda: {LINK})
    monkeypatch.setattr(d, "capture", lambda url: 1/0)
    assert d.run(NOW) == {"status":"withheld"}


def test_sudan_direct_and_verified_mirror(monkeypatch):
    direct, = [r for r in wire.FEEDS if r[0] == "Sudan Tribune"]
    mirror, = [r for r in wire.FEEDS if wire.GN_FALLBACK.get(r[1]) == direct[0]]
    monkeypatch.setattr(wire, "FEEDS", [direct, mirror])
    title = "More than 6,000 flee Sudan’s Gallabat areas after RSF attack, IOM says"
    url = "https://sudantribune.com/article/322794"
    entries = [story(title, url), story(title, "https://wrong.test/article/1"),
               story("Sudanese advocate named to New African’s 100 Most Influential Africans list", url+"2")]
    monkeypatch.setattr(wire, "get", lambda feed, cache=None: (feed, entries, ""))
    health = {}
    rows, _, _ = wire.collect(NOW, health)
    assert [r["url"] for r in rows] == [url]
    assert wire.feed_key(mirror) not in health or health[wire.feed_key(mirror)].get("standby")
    assert not wire.wanted(mirror, health, NOW)
    assert wire.wanted(mirror, {wire.feed_key(direct):dict(fails=1)}, NOW)


def test_lead_outside_twenty_url_preview_is_still_ranked_only_for_bound_version():
    feed, top = edition(-30, TITLE)
    feed["items"][0].update(sourceId="s", sourceVersion="v")
    event = feed["events"][0]
    event.update(items=["https://example.test/" + str(n) for n in range(20)], evidenceSources=[["s", "v"]])
    editions = [edition(-75), (feed, top), edition(0)]
    assert replay(editions)["stage"] == "top"
    feed["items"][0]["sourceVersion"] = "revised"
    assert replay(editions)["stage"] == "wire"


def test_control_outage_is_separate_from_missing_article():
    name = "Sudan Tribune"
    key = wire.feed_key((name, d.CONTROLS[name]))
    reference = {name:[story(link="https://sudantribune.com/article/12")]}
    editions = [edition(-75), edition(-30), edition(0)]
    for feed, _ in editions:
        feed["health"] = {key:dict(name=name, status="failed")}
    def state():
        return d.compare(reference, d.index(editions, NOW), NOW, control=True)["details"][0]["state"]
    assert state() == "source-unavailable"
    editions[-1][0]["health"][key].update(status="ok", lastOk=clock(-65))
    assert state() == "source-unavailable"
    editions[-1][0]["health"][key]["lastOk"] = clock(-1)
    assert state() == "no-match"


def test_late_recap_can_retrieve_overnight_coverage_without_fabricating_latency():
    before = edition(-660, "Houthi drone strike reportedly kills seven at school in Yemeni city of Taiz")
    before[0]["items"][0]["t"] = clock(-700)
    result = replay([before, edition(-75), edition(-45), edition(0)])
    assert result["state"] == "review-candidate" and "minutes" not in result
    before[0]["items"][0]["t"] = clock(-1200)
    assert replay([before, edition(-75), edition(-45), edition(0)])["state"] == "no-match"


def test_an_unavailable_official_source_is_said_and_does_not_stop_the_audit(monkeypatch):
    monkeypatch.setattr(d.sources, "summary", lambda data: [])
    empty = dict(panel={}, editions=0, states={}, publishers=[], details=[])
    text = d.summary(dict(sources={}, press=empty, controls=empty, ukmto=dict(status="unavailable", reason="wire-check"),
                          nga=dict(status="ok", named=1, unmatched=1, details=[dict(id="HYDROPAC 1/2026", state="unmatched")])))
    assert "UKMTO unavailable (wire-check)" in text and "HYDROPAC 1/2026" in text
