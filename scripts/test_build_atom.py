import xml.etree.ElementTree as ET

import build_atom as A

NS = {"a": "http://www.w3.org/2005/Atom"}


def ev(key, title, sev, material=None, last="2026-12-11T05:00:00Z"):
    return {"key": key, "title": title, "theatre": "hormuz", "tag": "Maritime", "severity": sev, "first": "2026-12-11T04:00:00Z",
            "last": last, "sources": ["Reuters", "Lloyd's List"], **({"material": material} if material else {})}


def test_feed_keeps_material_events_and_the_brief_newest_first():
    feed = {"updated": "2026-12-11T06:00:00Z", "events": [
        ev("a1", "Tanker hits mine east of Hormuz", 4),
        ev("b2", "Minor port notice", 2),
        ev("c3", "Qatar blames Iran for LNG tanker attack", 3, {"kind": "gcc-security", "label": "GCC security", "gulf": True}, last="2026-12-11T06:00:00Z"),
    ]}
    brief = {"generatedAt": "2026-12-11T02:00:00Z", "brief": {"date": "2026-12-11", "title": "Hormuz risk mounts", "bottomLine": "Ship-to-ship transfers move toward Oman & premiums rise."}}
    root = ET.fromstring(A.build(feed, brief))
    entries = root.findall("a:entry", NS)
    titles = [e.find("a:title", NS).text for e in entries]
    assert titles == ["Qatar blames Iran for LNG tanker attack", "Tanker hits mine east of Hormuz", "Daily brief, 2026-12-11: Hormuz risk mounts"]
    first = entries[0]
    assert first.find("a:id", NS).text.endswith(":event:c3")
    assert first.find("a:link", NS).get("href").endswith("#event/c3")
    assert "GCC security · Strait of Hormuz · severity 3 · 2 newsrooms: Reuters, Lloyd's List" == first.find("a:summary", NS).text
    assert "&" in entries[2].find("a:summary", NS).text
    assert root.find("a:updated", NS).text == "2026-12-11T06:00:00Z"


def test_entries_without_a_key_title_or_date_are_left_out():
    feed = {"events": [ev("", "No key", 5), ev("k", "", 5), {"key": "z", "title": "No date", "severity": 5}]}
    root = ET.fromstring(A.build(feed, {}))
    assert root.findall("a:entry", NS) == []


def test_main_leaves_the_file_alone_when_the_feed_is_empty(tmp_path, monkeypatch):
    (tmp_path / "feed.json").write_text('{"events": []}')
    out = tmp_path / "feed.xml"
    out.write_text("old")
    monkeypatch.setattr("sys.argv", ["build_atom", "--feed", str(tmp_path / "feed.json"), "--brief", str(tmp_path / "none.json"), "--out", str(out)])
    assert A.main() == 0
    assert out.read_text() == "old"


def test_alerts_json_lists_severe_developing_and_material_events_newest_first():
    feed = {"lastSuccessfulCheck": "2026-12-11T07:00:00Z", "events": [
        {**ev("a1", "Tanker hits mine east of Hormuz", 4), "countries": ["IR", 7], "timeline": [{"title": "Tanker hits mine east of Hormuz", "url": "https://example.com/a1"}]},
        ev("b2", "Minor port notice", 2),
        {**ev("c3", "Qatar blames Iran", 3, {"kind": "gcc-security", "label": "GCC security"}, last="2026-12-11T06:00:00Z"), "items": ["http://insecure.test/x"]},
        {**ev("d4", "Talks resume in Muscat", 2, last="2026-12-11T06:30:00Z"), "phase": "developing"},
        ev("", "No key", 5),
    ]}
    doc = A.build_alerts(feed)
    assert doc["generated"] == "2026-12-11T07:00:00Z"
    assert [a["key"] for a in doc["alerts"]] == ["d4", "c3", "a1"]
    by = {a["key"]: a for a in doc["alerts"]}
    assert by["a1"]["reason"] == "severity" and by["a1"]["countries"] == ["IR"] and by["a1"]["url"] == "https://example.com/a1"
    assert by["c3"]["reason"] == "material" and by["c3"]["label"] == "GCC security" and by["c3"]["url"] == ""
    assert by["d4"]["reason"] == "developing"


def test_main_writes_alerts_json_beside_the_feed(tmp_path, monkeypatch):
    import json
    (tmp_path / "feed.json").write_text(json.dumps({"events": [ev("a1", "Tanker hits mine", 5)]}))
    out, alerts = tmp_path / "feed.xml", tmp_path / "alerts.json"
    monkeypatch.setattr("sys.argv", ["build_atom", "--feed", str(tmp_path / "feed.json"), "--brief", str(tmp_path / "none.json"), "--out", str(out), "--alerts", str(alerts)])
    assert A.main() == 0
    assert json.loads(alerts.read_text())["alerts"][0]["key"] == "a1"


def test_high_severity_alert_keeps_the_claim_status():
    claim = ev("a1", "Claim of missile strike in the Gulf", 4)
    claim["evidence"] = {"status": "claimed", "independentCount": 0}
    alert = A.build_alerts({"events": [claim]})["alerts"][0]
    assert alert["evidence"] == claim["evidence"]


def test_a_list_made_without_a_model_is_not_a_daily_brief_entry():
    feed = {"newsEvidenceSchema": 2, "updated": "2026-12-25T12:00:00Z", "items": [], "events": []}
    brief = {"generatedAt": "2026-12-25T12:00:00Z", "model": "", "brief": {"date": "2026-12-25", "title": "Regional wire brief", "bottomLine": "A list."}}
    assert "<entry>" not in A.build(feed, brief)
    assert "Regional wire brief" in A.build(feed, {**brief, "model": "gemini"})
