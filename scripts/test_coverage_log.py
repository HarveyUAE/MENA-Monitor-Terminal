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
