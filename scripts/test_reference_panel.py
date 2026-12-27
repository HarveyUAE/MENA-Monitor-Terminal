"""Independent audit sample boundaries, including ambiguous regional names."""
from datetime import datetime, timezone

import development_coverage as audit

NOW = datetime(2026, 12, 27, 17, tzinfo=timezone.utc)


def article(title, url="https://www.dawn.com/news/story"):
    return dict(title=title, link=url, date=NOW.isoformat())


def test_reference_authority_requires_publisher_https_and_standard_port():
    title = "Missiles strike Omdurman"
    invalid = ["https://www.dawn.com" + suffix + "/news/story"
               for suffix in (":abcd", ":8443", ":", ":0", ":4430", "@wrong.example", ".example", "\n")]
    invalid.extend(["https://@www.dawn.com/news/story", "http://www.dawn.com/news/story",
                    "https://[malformed", "https://user:pwd@www.dawn.com/news/story"])
    health, refs = audit.references({"Dawn": [article(title, url) for url in invalid]}, NOW)
    assert health["Dawn"] == "no-recent-valid-entries" and not refs
    for url in ("https://www.dawn.com/news/story", "https://WWW.DAWN.COM:443/news/story"):
        health, refs = audit.references({"Dawn": [article(title, url)]}, NOW)
        assert health["Dawn"] == "ok" and len(refs) == 1


def test_ambiguous_names_alone_do_not_make_a_regional_reference():
    titles = ["RSF condemns attacks on journalists in Mali", "South Sudan army clashes near Juba",
              "South–Sudan clashes leave ten dead", "South Sudanese troops launch attack near Juba", "Jordan scores as Chicago Bulls attack the basket"]
    health, refs = audit.references({"Dawn": [article(t) for t in titles]}, NOW)
    assert health["Dawn"] == "ok" and not refs


def test_independent_signals_keep_cross_border_reports_and_regional_actions(monkeypatch):
    titles = {
        "Missiles strike Omdurman": "security",
        "Fighting in Khartoum intensifies": "security",
        "United Arab Emirates central bank holds rates steady": "economy",
        "Egypt central bank holds discount rate steady": "economy",
        "South Sudan and Sudan agree to ceasefire": "politics",
        "South Sudan army clashes near Sudan border": "security",
        "RSF condemns attacks on journalists in Gaza": "security",
        "RSF clashes with army near Ethiopian border": "security",
        "Jordan intercepts missiles heading toward Israel": "security",
        "Israeli shelling damages water station in southern Syria": "security",
        "Beirut flights to resume after protests": "transport",
    }
    monkeypatch.setattr(audit.wire, "editorial_keep", lambda *a: False)
    monkeypatch.setattr(audit.wire, "relevance_keep", lambda *a: False)
    rows = [article(t, f"https://www.dawn.com/news/{i}") for i, t in enumerate(titles)]
    _, refs = audit.references({"Dawn": rows}, NOW)
    assert {r["title"]: r["topic"] for r in refs} == titles


def test_bbc_and_dw_keep_known_publisher_hosts():
    for name, url, catalog in [
        ("BBC News", "https://www.bbc.co.uk/news/story", audit.CONTROLS),
        ("BBC News", "https://www.bbc.com/news/story", audit.CONTROLS),
        ("DW", "https://www.dw.com/en/story", audit.PANEL),
    ]:
        _, refs = audit.references({name: [article("Fighting in Khartoum", url)]}, NOW, catalog)
        assert [ref["link"] for ref in refs] == [url]
