import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from fetch_feeds import Holds, held_guide_sources, moderation_url

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "guides"
ID = re.compile(r"^[a-z][a-z0-9-]+$")
EXPECTED = set("iran hormuz redsea levant lebanon sudan syria opec iraq turkey horn gulf libya eastmed nile maghreb".split())


def load(name):
    return json.loads((DATA / f"{name}.json").read_text())


def test_all_guides_are_indexed_and_claim_references_resolve():
    guides = load("index")["guides"]
    assert len(guides) == 16
    assert {row["id"] for row in guides} == EXPECTED
    for menu in guides:
        guide = load(menu["id"])
        assert guide["id"] == menu["id"]
        assert {row["id"] for row in guide["chapters"]} >= {"summary", "origins", "actors", "disagreements", "outlook"}
        assert menu["chapters"] == [{k: section[k] for k in ("id", "title")} for section in guide["chapters"]]
        assert set(guide["related"]) <= EXPECTED - {guide["id"]}
        ids = []
        for section in guide["chapters"]:
            assert ID.fullmatch(section["id"])
            assert section["entries"] and section["reviewed"]
            for claim in section["entries"]:
                assert len(claim["text"].split()) >= 15
                assert claim["sources"] and set(claim["sources"]) <= guide["sources"].keys()
        for row in guide["milestones"]:
            assert row["sources"] and set(row["sources"]) <= guide["sources"].keys()
            ids.append(row["id"])
        assert len(ids) == len(set(ids))
        for source in guide["sources"].values():
            assert urlsplit(source["url"]).scheme == "https" and source["publisher"] and source["language"]
    assert 6 <= len(load("iran")["milestones"]) <= 12


def test_hold_propagates_to_only_affected_guide_references():
    url = load("iran")["sources"]["doha"]["url"]
    assert held_guide_sources(DATA, Holds([moderation_url(url)])) == {"iran": ["doha"]}
