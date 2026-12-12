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
