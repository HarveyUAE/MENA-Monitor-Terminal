import pytest
import compare_news as c


def test_compare_uses_exact_urls_and_preserves_stale_state():
    ref = {"categories": {"middleeast": {"items": [
        {"source": "Yemen Online", "link": "http://yemenonline.info/politics/123"},
        {"source": "Another", "link": ""}]}}, "coverage": {"state": "complete"}, "generatedAt": "a"}
    mena = {"items": [{"url": "https://yemenonline.info/politics/123"}, {"url": ""}],
            "coverage": {"state": "stale"}, "checkedAt": "b", "lastSuccessfulCheck": "a"}
    result = c.compare(ref, mena)
    assert result["matchedLinks"] == 1 and result["referenceSelected"] == 2
    assert result["menaState"] == "stale" and result["menaSuccessful"] == "a"
    with pytest.raises(ValueError):
        c.compare(ref, dict(mena, items=[]))


def test_no_key_no_request(monkeypatch):
    monkeypatch.delenv("WORLDMONITOR_API_KEY", raising=False)
    monkeypatch.setattr(c, "read_live", lambda url: pytest.fail("unexpected request"))
    with pytest.raises(SystemExit):
        c.live()


def test_sample_preserves_missing_feeds_and_removes_xml(monkeypatch, tmp_path):
    import sample_news as s
    seen = []
    def capture(directory, feed):
        seen.append(directory)
        return feed[0] != "The Guardian"
    monkeypatch.setattr(s, "capture", capture)
    monkeypatch.setattr(c, "read_live", lambda url: (dict(coverage={"state":"fresh"}, checkedAt="a"), 100))
    monkeypatch.setattr(c, "replay", lambda world, directory, published: dict(feeds=13))
    assert s.sample(tmp_path)["replay"]["feeds"] == 13
    assert len(seen) == 14 and not seen[0].exists()
    monkeypatch.setattr(s, "capture", lambda directory, feed: False)
    with pytest.raises(ValueError):
        s.sample(tmp_path)
