"""The claim rules, held to hand-labelled pairs and to the cases that showed readers one event under another's headline."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import claims as C
import digest_quality as D
import fetch_feeds as F
import news_index as N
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
    # "reviewed" was drawn and labelled by a second reader, who had not seen what the rules say.
    for pairs in ("roles", "reviewed"):
        judged = [(C.role(lead, title) == "carries", label) for lead, title, label in BENCH[pairs]]
        found = sum(yes for yes, label in judged if label == "yes")
        wrong = sum(yes for yes, label in judged if label == "no")
        partly = sum(yes for yes, label in judged if label == "partly")
        assert found / sum(label == "yes" for _, label in judged) >= .83, pairs
        assert found / (found + wrong) >= .93, pairs
        assert found / (found + wrong + partly) >= .75, pairs


def test_no_summary_of_another_event_passes_and_good_ones_stay():
    judged = [(C.tells(headline, text, title), label) for headline, title, text, label in BENCH["summaries"]]
    assert not any(fit for fit, label in judged if label == "no")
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


def test_somebodys_word_ranks_by_the_newsrooms_that_report_the_event_themselves():
    """On 2 January the strikes on Iran stood in 20th place, "Attributed to Trump", while eight newsrooms reported them on their own account."""
    said = ("US Launches Missile and Drone Strikes in Iran, Trump Says", "Reuters", "wire", "A1")
    own = [("US and Israel launch airstrikes against Iran as Trump issues new threat", "The Guardian", "multi", "B2"), ("US, Israel Resume Major Strikes on Iran in Joint Operation", "The Defense Post", "multi", "C3"),
           ("US launches major new strikes on Iran", "News of Bahrain", "multi", "C3"), ("US struck Iran, threatens its energy sector", "Shafaq News", "multi", "C3"),
           ("US, Israel relaunch war on Iran with large-scale strikes", "The New Arab", "multi", "C3")]
    quoting = [(f"Trump says US struck Iran in {how} attack", source, "multi", "B2") for how, source in
               (("missile", "BBC News"), ("drone", "Al Jazeera English"), ("aerial", "CNN"), ("overnight", "France 24"), ("massive", "DW"))]
    alone, five, four, quoted = (event(reports)[0] for reports in ([said, own[0]], [said, *own], [said, *own[:4]], [said, *quoting]))
    assert all(N.evidence_label(e["evidence"]) == "Attributed to Trump, not independently confirmed" for e in (five, four, quoted))
    assert five["score"] > 1.2 * alone["score"] and four["score"] == pytest.approx(alone["score"], rel=.1) and quoted["score"] == pytest.approx(alone["score"], rel=.1)
    oil = [("Drone attack halts oil output at Saudi refinery, Trump says", "The Defense Post", "multi", "C3"), *((title, source, "multi", "C3") for title, source in (
           ("Drone attack halts oil output at Saudi refinery on Friday", "News of Bahrain"), ("Drone attack halts oil production at refinery in Saudi Arabia", "Shafaq News"),
           ("Saudi refinery halts oil output after drone attack", "The New Arab"), ("Oil output halted at Saudi refinery by drone attack", "Gulf Daily News"),
           ("Attack by drone halts oil output at a Saudi refinery", "Jordan News"), ("Drone attack stops oil output at Saudi refinery", "Zawya")))]
    few, many = (F.build_events([{"identity": None, "members": [{**row, "countries": ["SA"]} for row in rows(reports)]}], NOW)[0] for reports in (oil[:3], oil))
    assert many["score"] > 1.2 * few["score"] and many.get("material") == few.get("material") is None        # only the rank follows them


def test_an_explosion_does_not_tell_who_struck():
    """On 2 January five reports of explosions in Iran counted as confirming that the US and Israel had struck it."""
    lead = "US, Israel launch joint airstrikes on Iran as explosions rock Tehran, Mashhad"
    for title in ("Blasts hit several Iranian cities, including Tehran", "Explosions reported in Iranian cities after Trump meets with security aides", "Report: Explosions heard in Iran",
                  "Iranian state media reports explosions in Tehran and other cities as US-Iran tensions ratchet up", "Explosions heard in Iran as Trump weighs strikes"):
        assert C.role(lead, title) == "related", title
    for clause in (", explosions heard nationwide", " with huge explosions heard nationwide", " - blasts heard"):
        assert C.role("US and Israel launch new strikes against Iran" + clause, "Blasts heard in Tehran, Mashhad and other Iranian cities") == "related", clause
        assert C.role("US and Israel launch new strikes against Iran" + clause, "Explosions heard across Iran after US military action") == "carries", clause
    for title in ("US, Israel launch fresh strikes on Iran, Axios reporter says", "US-Israel launch fresh strikes on Iran",
                  "Explosions heard across Iran after US and Israel launch airstrikes", "Explosions rock Tehran and Mashhad as Israel says it has begun attacking Iran"):
        assert C.role(lead, title) == "carries", title
    assert C.role("IRGC launches missiles at base in Erbil", "Iran claims responsibility for blasts near Erbil base") == "carries"
    assert C.role("Explosions rock Tehran and Mashhad", "Explosions heard in Tehran, Mashhad: Iranian media") == "carries"
    for lead, title in (("Tanker hit by missile off Oman coast near Sohar", "Explosion on tanker off Oman near Sohar"), ("Iranian tanker struck off Oman coast near Sohar", "Explosion on tanker off Oman near Sohar"),
                        ("Iran Says 3 Oil Tankers Struck Mines in Strait of Hormuz", "Three oil tankers explode west of Strait of Hormuz, North of Khasab"),
                        ("Three Dead in Damascus Car Bomb", "Syrian interior ministry says car explosion kills 3 in Damascus")):
        assert C.role(lead, title) == "carries", title             # the first says who was hit, and nobody says who did it


def test_what_happened_is_not_who_said_it():
    for title in ("Explosions rock Iran as blasts heard in Tehran and Mashhad, attempted assassination reported", "Two ships struck by unknown projectiles in Strait of Hormuz, fires reported",
                  "Explosion reported near oil tanker off Iraq’s Al-Faw peninsula", "Five said killed in strikes across Gaza on Wednesday", "JPMorgan Said to Facilitate Milestone Payment to Syria From Zain",
                  "Israel strikes alleged Hezbollah facility in eastern Lebanon", "Gunfire reported in Tripoli", "Yemen: Fuel Shortages Reported in Sanaa", "Wall Street gains, oil dips after US inflation report"):
        assert not F.attributed_speaker(title), title
    for title, who in (("No immediate plan for further military action in Iran, says Trump after Eisenkot meeting", "Trump"), ("Tanker reports explosion off Oman", "the tanker"), ("Hamas said dead hostages will be returned Thursday", "Hamas"),
                       ("Coalition against airstrikes says Yemen raids broke law", "Coalition against airstrikes"),
                       ("Yemen Says Top Commander Killed Leading Offensive to Break Taiz Siege", "Yemen"), ("Hezbollah exploited Assad’s downfall to rebuild military capabilities, NYT reports", "NYT")):
        assert F.attributed_speaker(title) == who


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
    assert D.mine_claim("Two tankers hit mines in Hormuz")
    for title in ("US strikes Iranian mine-laying ships near Hormuz", "US airstrikes hit Iranian mine storage near Hormuz"):
        assert not D.mine_claim(title), title


def test_a_contradiction_never_counts_as_support():
    for lead, title in (("Ships in Hormuz hit by strikes, not mines: sources, AFP analysis", "Iran’s IRGC says two more oil tankers hit mines in Hormuz"),
                        ("Iran: 14 tankers hit naval mines near Hormuz in 72 hours", "US Says Iran Is Lying About Tankers Hitting Mines in Hormuz"),
                        ("Iran reports fires on two oil tankers near Hormuz", "Iran war live: US says Iran ‘lying’ about tankers hitting mines in Hormuz"),
                        ("US strikes Houthi targets in Hodeidah", "US says it did not strike Houthi targets in Hodeidah"),
                        ("Two tankers hit mines in Hormuz", "No evidence tankers hit mines in Hormuz, UKMTO says"),
                        ("Hamas accepts ceasefire proposal", "Hamas rejects ceasefire proposal"),
                        ("Oil falls 3% after Trump comments", "Oil rises 3% after Trump comments"),
                        ("Kuwait closes airport after drone attack", "Kuwait reopens airport after drone attack")):
        assert C.role(lead, title) == "related" == C.role(title, lead), title
    # The same denial in other words, and an aside in the negative, still agree.
    assert C.role("Saudi-led coalition denies Houthi claims of school evacuation", "Coalition says Houthi claims of school evacuation are baseless") == "carries"
    assert C.role("Oil falls as Trump rules out immediate Iran action", "Oil falls 3% after Trump says no immediate plans for Iran strikes") == "carries"
    assert C.role("Tanker hit off Oman, crew not hurt", "Tanker struck by projectile off Oman") == "carries"


def test_a_headline_about_the_aftermath_keeps_reports_of_the_incident_it_names():
    lead = "Qatar's Nakilat assesses damage after an LNG tanker was hit in Gulf"
    assert C.role(lead, "Nakilat LNG carrier Al Shamal hit by unidentified object in Arabian Gulf") == "carries"
    assert C.role(lead, "Nakilat's LNG carrier damaged in Gulf incident") == "carries"
    assert C.role("Iraq to send delegation to Iran after oil tanker attacks off Basra", "Three oil tankers attacked off Iraq's Basra port") == "related"


def test_small_tolls_have_to_agree():
    assert C.other_toll("Israeli attacks kill five in Gaza", "Israeli strikes kill 3 in Gaza")
    assert not C.other_toll("More than 40 injured in protest", "43 injured in protest")


def test_a_condemnation_in_the_text_is_no_summary_either():
    lead = "Iran-backed Iraqi militia says it struck U.S. base in Kuwait"
    assert not C.tells(lead, "The Arab League on Saturday strongly condemned drone attacks on Kuwait by armed groups in Iraq.", lead)
    statement = "Saudi Arabia: Attacks on Kuwait a Dangerous Escalation Undermining Regional Security"
    assert C.tells(statement, "Saudi Arabia strongly condemned the drone attacks on Kuwait and called them a dangerous escalation.", statement)


def test_silence_and_agreement_are_no_contradiction():
    meeting = "Trump Meets Eisenkot, Says No Immediate Plan to Hit Iran"
    for lead, other in ((meeting, "Israel's Eisenkot meets Trump for first talks"), (meeting, "Trump Meets with Israeli PM Eisenkot"),
                        ("Hezbollah refuses to disarm", "Hezbollah says it will not disarm"), ("Trump rules out strike on Iran", "Trump says US won't strike Iran"),
                        ("Israel gives Hamas three months to disarm", "If Hamas not disarmed in 3 months, Israel will act")):
        assert not C.contradicts(lead, other) and not C.contradicts(other, lead), (lead, other)
    assert C.contradicts("Trump orders strike on Iran", "Trump says he has 'no immediate plan' to strike Iran")
    assert C.contradicts("US strikes Iraq militia, no casualties", "US denies striking Iraq militia"), "no casualties is no denial"
    assert C.contradicts("Oil price climbs on tanker attacks", "Oil price retreats after tanker attacks")


def test_a_clause_after_a_colon_is_no_speaker():
    for title in ("Kuwait attack: Iraq arrests officials", "Gaza ceasefire: Israel to withdraw forces", "Israel bombs Gaza: strike hits hospital"):
        assert not F.attributed_speaker(title), title
    assert F.attributed_speaker("Trump meets Israel’s Eisenkot, says he has ‘no immediate plan’ on Iran") == "Trump"


def test_only_a_report_of_the_headline_is_marked_as_the_second_newsroom():
    found, members = event([KUWAIT[0], KUWAIT[2], KUWAIT[4], KUWAIT[1]])
    marks = N.milestones(members)
    assert marks[members[1]["url"]][0] == marks[members[2]["url"]][0] == "update"
    assert marks[members[3]["url"]][0] == "confirmation"
