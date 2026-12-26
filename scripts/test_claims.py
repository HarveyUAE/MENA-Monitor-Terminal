"""The claim rules, held to hand-labelled pairs and to the cases that showed readers one event under another's headline."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import claims as C
import fetch_feeds as F
import story_notes
import story_summaries as S

BENCH = json.loads((Path(__file__).parents[1] / "tests/fixtures/claims-benchmark.json").read_text())
NOW = datetime(2026, 12, 26, 16, tzinfo=timezone.utc)
TAIZ = [("Houthis kill seven in Yemen's Taiz, say Yemeni armed forces", "Middle East Eye", "partisan", "C3"),
        ("Yemen Army Says Houthi Drone Strike on Taiz School Shelter Killed 7", "The Defense Post (via Google News)", "aggregator", "C3"),
        ("Seven killed, 60 wounded in Houthi drone strike on school in Yemen's Taiz, government says", "Reuters (via Google News)", "aggregator", "B3"),
        ("7 civilians killed, 60 injured in Houthi attack on school in Yemen’s Taiz: Army", "Anadolu Agency", "state", "C3"),
        ("Yemen's Houthis say they targeted two power stations in Riyadh as strikes kill seven in Taiz, Yemen", "The Jerusalem Post", "regional", "B3")]
KUWAIT = [("Iran-backed Iraqi militia says it struck U.S. base in Kuwait", "Washington Post", "global", "B2"),
          ("Iraq's Kataib Hezbollah claims drone attack on US base in Kuwait", "The National", "regional", "B3"),
          ("UAE strongly condemns drone attacks on Kuwait from Iraq", "Khaleej Times", "regional", "B3"),
          ("Saudi Arabia strongly condemns drone attacks targeting Kuwait from Iraqi territory", "Saudi Press Agency", "official", "A1"),
          ("GCC condemns attacks on Kuwait", "Gulf News", "regional", "B3")]


def rows(reports):
    return [{"title": title, "source": source, "label": label, "grade": grade, "url": f"https://{i}.example/a", "eventKey": "k", "severity": 4,
             "t": (NOW - timedelta(minutes=90 - i)).isoformat(), "_ts": NOW - timedelta(minutes=90 - i), "theatre": "gulf", "tag": "Conflict",
             "summary": ""} for i, (title, source, label, grade) in enumerate(reports)]


def event(reports):
    members = rows(reports)
    return F.build_events([{"identity": None, "members": members}], NOW)[0], members


def test_roles_agree_with_the_labelled_headline_pairs():
    judged = [(C.role(lead, title) == "carries", label) for lead, title, label in BENCH["roles"]]
    found = sum(yes for yes, label in judged if label == "yes")
    wrong = sum(yes for yes, label in judged if label == "no")
    assert found / sum(label == "yes" for _, label in judged) >= .83
    assert found / (found + wrong) >= .93


def test_no_summary_of_another_event_passes_and_good_ones_stay():
    judged = [(C.tells(headline, text, title), label) for headline, title, text, label in BENCH["summaries"]]
    assert sum(bool(fit) for fit, label in judged if label == "no") <= 1
    good = [fit for fit, label in judged if label == "yes"]
    assert sum(map(bool, good)) / len(good) >= .97


def test_what_never_counts_as_the_same_claim():
    lead = "Iran-backed Iraqi militia says it struck U.S. base in Kuwait"
    assert C.role(lead, "UAE condemns attack on Kuwait") == "reacts"
    assert C.role(lead, "US denies Iraqi militia struck base in Kuwait") == "related"
    assert C.role("Israeli strike kills two in Gaza", "Israeli strike kills nine in Gaza") == "related"
    assert C.role("Second oil tanker hit by mine in Hormuz", "Third oil tanker hit by mine in Hormuz") == "related"
    assert C.role("Houthi drone hits power station in Riyadh", "Houthi drone hits power station in Jazan") == "related"
    assert C.role("Saudi-led coalition strikes Houthi targets", "Saudi-led coalition intercepts drone launched by Houthis") == "related"
    assert C.role("Saudi Arabia condemns attack on Kuwait", "Qatar condemns attack on Kuwait") == "reacts"


def test_a_live_page_paragraph_from_another_country_is_no_summary():
    headline = "Three Iranians killed in drone strike in Iraq"
    assert not C.tells(headline, "At least three separate Israeli attacks have killed five people across Gaza since dawn on Tuesday.", headline)
    assert C.tells(headline, "A US official said Washington carried out a drone strike in southern Iraq that killed three Iranians.", headline) == "yes"


def test_what_does():
    assert C.role("Tanker struck by projectile off Oman", "Vessel hit by missile in Gulf of Oman") == "carries"
    assert C.role("Kuwait says drones came from Iraq, condemns escalation", "Kuwait says drone attack was launched from Iraq") == "carries"
    assert C.role("السعودية تعترض صاروخا", "Saudi Arabia intercepts missile") == "carries", "wording it cannot read is left to the grouping"


def test_a_headline_only_one_report_supports_does_not_lead_the_story():
    found, members = event(TAIZ)
    assert found["title"].startswith("Seven killed, 60 wounded")
    assert found["evidence"]["independentCount"] == 3 and found["size"] == 5
    # Two reports are too few to overrule the usual order: the first of equal grade leads.
    assert event([TAIZ[4], TAIZ[2]])[0]["title"] == TAIZ[4][0]


def test_condemnations_neither_corroborate_nor_make_a_claim_official():
    found, members = event(KUWAIT)
    evidence = found["evidence"]
    assert evidence["status"] in {"claimed", "attributed"} and not evidence["official"]
    assert (evidence["independentCount"], evidence["outlets"], evidence["reactions"], found["size"]) == (2, 2, 3, 5)
    assert [m.get("claimRole") for m in members] == [None, None, "reacts", "reacts", "reacts"]


def test_reactions_do_not_raise_the_rank():
    assert event(KUWAIT)[0]["score"] <= event(KUWAIT[:2])[0]["score"] * 1.01


def test_a_role_from_an_earlier_run_is_cleared():
    members = rows(KUWAIT[:2])
    members[1]["claimRole"] = "related"
    F.build_events([{"identity": None, "members": members}], NOW)
    assert "claimRole" not in members[1]


def test_the_note_rests_on_reports_of_the_headline():
    found, members = event(KUWAIT)
    picked = story_notes.select_reports({**found, "summary": {"url": members[2]["url"]}}, members)
    assert {row["title"] for row in picked} <= {KUWAIT[0][0], KUWAIT[1][0]}


def test_the_summary_slot_never_shows_a_condemnation_of_the_event():
    items = rows(KUWAIT[:3])
    for row in items:
        row["snippet"] = ""
    items[2]["snippet"] = "The UAE has condemned in the strongest terms the attacks targeting Kuwait, using several drones launched from Iraqi territory."
    feed = {"items": items, "events": [{"key": "k", "title": items[0]["title"]}]}
    closed = lambda url: (_ for _ in ()).throw(OSError())
    assert "k" not in S.build(feed, {}, fetch=closed, now=NOW, limit=0)["stories"]
    items[1]["snippet"] = "Iraq's Kataib Hezbollah on Friday claimed a drone attack on a US base in Kuwait, calling it retaliation for a strike on its fighters."
    assert S.build(feed, {}, fetch=closed, now=NOW, limit=0)["stories"]["k"]["publisher"] == "The National"


def test_credits_after_a_colon_name_the_speaker():
    for title, who in (("4 tankers on fire in Strait of Hormuz after explosions: Iran state media", "Iran state media"),
                       ("Coalition: Houthi drone attack targets gas company in Jeddah", "Coalition"),
                       ("UN: More than 18.8 million people in Yemen face acute food insecurity", "UN"),
                       ("Two more tankers explode in Hormuz Strait: IRGC Navy", "IRGC Navy")):
        assert F.attributed_speaker(title) == who
    for title in ("Middle East war: Trump warns Iran", "Israel’s new government: Caught between change and survival", "Sudan: Army takes key town"):
        assert not F.attributed_speaker(title), title


def test_newsrooms_repeating_a_mine_claim_do_not_confirm_it():
    found, _ = event([("Two oil tankers hit mines near Strait of Hormuz", source, "regional", "B3") for source in ("Shafaq News", "Gulf News", "The National")])
    assert found["evidence"]["status"] == "reported"
