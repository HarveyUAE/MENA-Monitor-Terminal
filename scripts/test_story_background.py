import json
from pathlib import Path

from story_background import background
from news_evidence import extract_update


def test_context_respects_subject_and_withdrawals():
    path = Path(__file__).parents[1] / "data" / "guides"
    def report(title, key):
        return dict(theatre="iran", title=title, sourceId=key, sourceVersion="rev1")
    feed = {"items":[report("Tehran discusses nuclear enrichment", "a"),
                     report("Saudi nuclear agreement under review", "b"),
                     report("Iran football qualifiers", "c"),
                     report("Iran nuclear updates live", "d")]}
    result = background(feed, path)
    assert set(result["matches"]) == {"a"}
    rev, key = result["matches"]["a"]
    assert rev == "rev1" and key.startswith("iran/origins/")
    assert result["entries"][key]["refs"]
    assert not any("approvedUpdate" in row for row in feed["items"])
    feed["curatedOnly"] = True
    assert not background(feed, path)
    feed["guideWithdrawals"] = {"iran":list(json.loads((path / "iran.json").read_text())["sources"])}
    assert not background(feed, path)["matches"]


def test_clause_cannot_drop_qualification_or_attribution():
    prefix = "Jordan has opened a new solar power facility near Aqaba to supply electricity to local schools"
    row = dict(title="Jordan opens solar facility in Aqaba",url="https://www.jordannews.jo/article",source="Jordan News")
    def extract(tail):
        return extract_update(dict(row,summary=prefix+", which "+tail))[0]
    assert extract("will receive their power directly from the grid through existing local infrastructure.") == prefix+"…"
    for tail in ["turned out to be false after an investigation by the local newspaper.",
                 "officials said was originally planned in a separate part of the city.",
                 "has not received the required government approval for its planned operations.",
                 "could be delayed if funding for transmission lines is withheld.",
                 "will receive their power directly from the grid through existing local infrastructure…"]:
        assert not extract(tail)
