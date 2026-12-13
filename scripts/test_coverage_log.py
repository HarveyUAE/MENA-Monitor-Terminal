from coverage_log import classify, coverage_log, LABELS


def test_families():
    assert classify([])["label"] == LABELS[3]
    assert classify([{"source":"Reuters World"},{"source":"BBC", "reportingOrigin":"Reuters"}])["label"] == LABELS[1]
    assert classify([{"source":s, "label":"aggregator"} for s in ["A","B"]])["label"] == LABELS[2]
    assert classify([{"source":s, "label":"aggregator"} for s in ["Reuters (via Google News)","BBC"]])["label"] == LABELS[0]


def test_transitions():
    def run(day, n, prev, stale=False, rev=""):
        rows = [{"source":s,"url":s} for s in ["BBC","Reuters"][:n]]
        feed = {"checkedAt":f"2026-12-{day:02}T12:00:00Z","items":rows,"events":[{"eventId":"e","items":[x["url"] for x in rows]}],
                "coverage":{"servedStale":stale},"moderationRevision":rev}
        feed["publisherCoverage"] = coverage_log(feed,prev)
        return feed
    a=run(1,1,{})
    assert not run(2,2,a,True)["publisherCoverage"]["changes"]
    b=run(2,2,a)
    assert len(run(3,2,b)["publisherCoverage"]["changes"]) == 1
    assert run(3,1,b)["publisherCoverage"]["changes"][0]["to"] == LABELS[1]
    assert not run(4,1,b,rev="held")["publisherCoverage"]["changes"]
    assert not run(10,2,b)["publisherCoverage"]["changes"]


def test_source_scores():
    from coverage_log import source_scores, credibility
    assert credibility(1, "low", 1) == 84
    assert credibility(1, "low", 99) == 100
    assert credibility(2, "medium", 1) == 52
    assert credibility(1, "high", 5) == 40
    rows = [{"source": name, "sourceId": name, "url": name, "eventId": "a"}
            for name in ["Reuters", "Reuters (via Google News)", "BBC News", "Unknown"]]
    event = {"eventId": "a", "items": [r["url"] for r in rows[:3]],
             "publisherCoverage": classify(rows[:3])}
    result = source_scores({"items": rows, "events": [event]})
    assert result["Reuters"] == result["Reuters (via Google News)"]
    assert result["Reuters"]["families"] == 2
    assert "Unknown" not in result
    event["items"] = []
    assert source_scores({"items": rows, "events": [event]})["Reuters"]["families"] == 1


def test_comparison_requires_distinct_families_and_versions():
    from coverage_log import comparison
    a = dict(source="Reuters", title="Egypt approves regional transport agreement with Jordan",
             t="2026-12-01T01:00:00Z",sourceId="a",sourceVersion="v1")
    b = dict(a,source="BBC News",title="Egypt approves transport agreement for rail and road investments",
             t="2026-12-01T02:00:00Z",sourceId="b",sourceVersion="v2")
    names = ["Reuters","BBC News"]
    assert [r["version"] for r in comparison([b,a],names)] == ["v1","v2"]
    assert not comparison([a,dict(b,reportingOrigin="Reuters")],names)
    assert not comparison([a,dict(b,title=a["title"])],names)
    assert not comparison([a,dict(b,title=b["title"].replace("approves","rejects"))],names)
    assert not comparison([a,dict(b,sourceVersion="")],names)


def test_history_anchors_archive_and_keeps_differences_separate():
    from coverage_log import story_history
    from datetime import datetime, timezone
    now = datetime(2026,12,13,18,tzinfo=timezone.utc)
    a = dict(t="2026-12-13T10:00:00Z", title="Iran foreign minister visits Libya for first time in 15 years",
             eventId="a", sourceId="current", source="A", url="https://a.example/item")
    b = dict(a, url="https://b.example/story", source="B", t="2026-12-12T12:00:00Z",
             title="Iran foreign minister visits Libya after 17 years", approvedUpdate={"text":"old claim"})
    feed = {"items":[a],"events":[dict(title=a["title"],eventId="a",items=[a["url"]])]}
    archive = {"version":1,"items":[b]}
    history = story_history(feed, archive, now, set())["a"]
    assert [x["years"] for x in history["reports"]] == ["17","15"]
    assert "approvedUpdate" not in history["reports"][0]
    assert history["reports"][1]["sourceId"] == "current"
    for change in (dict(eventId="b"),dict(t="2026-12-05T00:00:00Z"),dict(url=a["url"]),
                   dict(title=a["title"]),dict(title="Iran and Libya observe a holiday")):
        assert not story_history(feed,dict(archive,items=[dict(b,**change)]),now,set())
    assert not story_history(feed,archive,now,{b["url"]})
    assert not story_history(feed,dict(archive,curatedOnly=True),now,set())
    assert not story_history(feed,dict(archive,moderationRevision="other"),now,set())
