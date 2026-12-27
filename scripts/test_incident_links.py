"""No network, training or changes to evidence are needed to link a headline."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from incident_links import link_incidents
from story_links import key

NOW = datetime(2026, 12, 21, 20, tzinfo=timezone.utc)
HORMUZ = ["Two Vessels Struck, Set Ablaze in Hormuz",
          "Two more ships attacked in Hormuz as Iran remains defiant",
          "Two Ships Hit by Unknown Projectiles in Strait of Hormuz"]


def link(titles, ages=None, cache=None):
    rows = [dict(title=title, eventKey=f"k{i}", t=(NOW - timedelta(hours=age)).isoformat())
            for i, (title, age) in enumerate(zip(titles, ages or range(len(titles))))]
    return link_incidents(rows, [], NOW, cache)


def cached(titles, **patch):
    return {**dict(at=NOW.timestamp(), keys=list(map(key, titles)),
                   edges=[[0, 1, .96]], model="gemini-embedding-2"), **patch}


def test_current_hormuz_reports_include_unranked_and_keep_evidence_separate():
    rows = [dict(title=t, eventKey=str(i), eventId="old" + str(i),
                 publishedAt=(NOW - timedelta(hours=i * 1.9)).isoformat()) for i, t in enumerate(HORMUZ)]
    rows.insert(0, dict(rows[0], title="Another story from the same topic"))
    events = [dict(title=HORMUZ[0], key="0", items=["one", "two"])]
    original = deepcopy((rows, events))
    [g] = link_incidents(rows, events, NOW)
    assert set(g["keys"]) == {"0", "1", "2"}
    assert g["kind"] == "possible" and not g["ai"] and "2 vessels" in g["reason"]
    assert (rows, events) == original
    assert link_incidents(rows[:1] + rows[2:3], events, NOW) == []


@pytest.mark.parametrize("titles,detail", [
    (["UKMTO #258 · Attack · Gulf of Oman", "UKMTO incident 258: tanker hit in Gulf of Oman"], "258"),
    (["UKMTO Warning No. 258-26: tanker struck off Sohar", "UKMTO #258/26 Oil tanker hit near Sohar"], "258-26"),
    (["Tanker IMO 9387421 attacked in Hormuz", "Ship struck in Strait of Hormuz (IMO: 9387421)"], "9387421"),
    (["MV Ocean Star seized off Fujairah", "Vessel named Ocean Star detained near Fujairah"], "Ocean Star"),
    (["Tanker Ocean Star seized off Fujairah", "Ship ‘Ocean Star’ detained near Fujairah"], "Ocean Star"),
    (["12 dead, 31 injured in Sharjah truck-bus collision on Emirates Road",
      "Twelve killed after lorry hits bus on highway in UAE's Sharjah"], "12 dead"),
])
def test_distinct_identifiers_or_specific_vehicle_collision(titles, detail):
    [group] = link(titles, [1, 8])
    assert group["kind"] == "matched" and detail in group["reason"]
    assert group["keys"] == ["k0", "k1"] and not group["ai"]


@pytest.mark.parametrize("a,b", [
    (HORMUZ[0], "3 ships attacked in Hormuz"),
    (HORMUZ[1], "2 ships seized in Hormuz"),
    (HORMUZ[2], "Two ships attacked in the Gulf of Oman"),
    (HORMUZ[1], "Two vessels lift oil exports in the Strait of Hormuz"),
    (HORMUZ[0], "Two ships hit in Hormuz and Jeddah port attacked"),
    (HORMUZ[0], "Likely Houthi attack kills 1 at Saudi port, 2 vessels struck in Hormuz"),
    (HORMUZ[0], "Iran denies two vessels struck in Hormuz"),
    (HORMUZ[0], "Two ships attacked in Hormuz?"),
    (HORMUZ[0], "Two ships hit in Hormuz as six sailors missing after separate raid"),
    (HORMUZ[1], "Two vessels strike a terminal in Hormuz"),
    ("UKMTO #258: Ship seized in Hormuz", "UKMTO #259: ship seized in Hormuz"),
    ("UKMTO #258: Ship seized in Hormuz", "UKMTO #258: ship released in Hormuz"),
    ("UKMTO #258: MV Dawn attacked in Hormuz", "UKMTO #258: MV Star attacked in Hormuz"),
    ("Ship IMO 1000001 seized in Hormuz", "Vessel IMO 2000002 seized in Hormuz"),
    ("Two tankers hit by missiles off Fujairah", "2 tankers hit by drones off Fujairah"),
    ("Two tankers hit near Fujairah", "Two container ships hit near Fujairah"),
    ("MV Sun hit near Sohar", "MV Sun struck off Fujairah"),
    ("Houthi drones hit two ships near Jeddah", "Iranian drones hit two ships near Jeddah"),
    ("Sharjah truck-bus crash kills 12", "Sharjah truck-bus collision kills 13"),
    ("12 dead, 31 injured in Sharjah truck-bus crash", "12 dead, 30 injured in Sharjah truck-bus collision"),
    ("Sharjah truck-bus crash kills 12", "Sharjah car-bus collision kills 12"),
    ("Two gold mines collapse in Sudan", "Two mines in Sudan hit by heavy rains"),
    ("Iran seizes ship in Strait of Hormuz", "Tanker detained near Hormuz"),
])
def test_embedding_cannot_override_conflicting_or_weak_facts(a, b):
    assert link([a, b], cache=cached([a, b])) == []


def test_cache_is_optional_fresh_and_bound_to_both_titles():
    titles = HORMUZ[:2]
    assert not link(titles, [0, 5])
    assert link(titles, [0, 5], cached(titles))[0]["ai"]
    for invalid in (dict(at=NOW.timestamp()-7200), dict(at=NOW.timestamp()+10),
                    dict(keys=[key(titles[0]), key("Correction")]), dict(model="unknown"),
                    dict(edges=[[0, 1, .99], [0, 4, .99]]), dict(edges=[[0, 1, float("nan")]]),
                    dict(edges=[[0, 1, True]]), dict(edges=[[0, 1, .79]])):
        assert not link(titles, [0, 5], cached(titles, **invalid))
    assert not link(titles, [0, 25], cached(titles))
    assert not link(titles, [-1, 0], cached(titles))


def test_no_chaining_or_duplicate_members():
    [group] = link(HORMUZ, [0, 3, 6])
    assert group["keys"] == ["k0", "k1"]


@pytest.mark.parametrize("a,b", [
    ("UKMTO 2026: vessel attacked in Hormuz", "UKMTO 2026: ship struck in Hormuz"),
    ("UKMTO 2 vessels attacked", "UKMTO 2 tankers hit"),
    ("UKMTO #258 and #259: tankers attacked in Hormuz", "UKMTO #258: tanker hit in Hormuz"),
    ("UKMTO Warning 258-26: tanker hit off Sohar", "UKMTO advisory 258-26: tanker struck off Sohar"),
    ("UKMTO #258: two more ships attacked near Sohar", "UKMTO #258: two ships attacked near Sohar"),
    ("UKMTO #258: tanker hit in Hormuz", "UKMTO #258: warning of likely tanker attack in Hormuz"),
    ("UKMTO #258: tanker attacked off Sohar in Hormuz", "UKMTO #258: ship hit off Sohar"),
    ("UKMTO #258: MV Blue Star hit on Monday", "UKMTO #258: MV Blue Star struck on Sunday"),
    ("UKMTO #258: IMO 1234567 hit off Fujairah", "UKMTO #258: IMO 7654321 hit off Fujairah"),
    ("Two vessels attacked in Hormuz", "Two ships attack near Hormuz"),
    ("12 dead in Sharjah truck-bus crash on Emirates Road", "12 killed in Sharjah truck-bus crash on Creek Road"),
    ("Sisi and Eisenkot discuss Gaza", "Sisi and Netanyahu discuss Gaza"),
    ("Sisi and Eisenkot discuss Gaza", "Eisenkot rejects talks with Sisi on Gaza"),
    ("Sisi and Eisenkot discuss Gaza", "Eisenkot calls for talks with Sisi on Gaza"),
    ("Sisi and Eisenkot discuss Gaza by phone", "Sisi and Eisenkot meet in person on Gaza"),
    ("Sisi discusses Gaza with Eisenkot", "Eisenkot discusses Hormuz with Sisi"),
    ("Tehran car blast kills two in assassination", "Assassination near Tehran kills three in explosion"),
    ("Assassination of judge in Tehran blast", "Tehran scientist killed in assassination blast"),
    ("Tehran car blast kills two in assassination", "Assassination in Tehran leaves two shot"),
    ("Tehran car blast kills two in assassination", "Two die in Tehran car explosion"),
])
def test_reference_reuse_and_non_maritime_vetoes(a, b):
    assert not link([a, b], cache=cached([a, b]))


def test_two_named_participants_shared_subject_and_talks_require_fresh_support():
    titles = ["Eisenkot and Egypt's Sissi discuss Gaza in first call, seek to deepen ties",
              "Sisi Urges Implementation of Trump's Gaza Plan in Talks with Eisenkot"]
    assert not link(titles)
    [group] = link(titles, cache=cached(titles))
    assert group["kind"] == "possible" and group["ai"] and "Gaza" in group["reason"]
    assert not link(titles, cache=cached(titles, at=NOW.timestamp()-7200))


def test_rare_action_requires_nearby_time_blast_location_and_cache():
    titles = ["Israel suspected in assassination of Iran scientist near Tehran",
              "Car blast kills two near Tehran in ‘targeted assassination,’ Iranian media say"]
    rows = [dict(title=t, eventKey=str(i), t=NOW.isoformat()) for i, t in enumerate(titles)]
    assert not link_incidents(rows, [], NOW, cached(titles))
    rows[0]["summary"] = "Israel is suspected of assassinating a senior scientist in an explosion near Tehran."
    assert not link_incidents(rows, [], NOW)
    [group] = link_incidents(rows, [], NOW, cached(titles))
    assert group["kind"] == "possible" and group["ai"] and "Tehran" in group["reason"]
    rows[0]["t"] = (NOW-timedelta(hours=2)).isoformat()
    assert not link_incidents(rows, [], NOW, cached(titles))


def test_ranking_a_single_crash_update_does_not_break_the_match():
    first = "Sharjah truck-bus crash kills 12, injures 31"
    second = "Twelve killed after lorry hits bus on highway in UAE's Sharjah"
    lead = first + ": Latest updates on Emirates Road accident"
    assert link([lead, second])[0]["kind"] == "matched"
    for suffix in ("Live updates on Emirates Road accident", "Latest updates across the UAE",
                   "Latest updates on Dubai Road accident", "Latest updates on another road accident"):
        assert not link([first + ": " + suffix, second])


def crash_row(key, title, age, summary=""):
    return dict(eventKey=key, title=title, summary=summary, t=(NOW - timedelta(minutes=age)).isoformat())


GULF = crash_row("gulf", "Sharjah truck-bus crash kills 12, injures 31: Latest updates on Emirates Road accident", 296)
ARAB = crash_row("arab", "12 killed, 31 injured as truck crashes into bus on Sharjah’s Emirates Road", 55)
BBC = crash_row("bbc", "Twelve killed after lorry hits bus on highway in UAE's Sharjah", 557)
SHORT = crash_row("short", "UAE's Sharjah road accident kills 12: police", 636,
                  '"The accident killed 12 people and wounded 31 others, 11 of them seriously," police said in a statement.')


@pytest.mark.parametrize("anchor", [GULF, ARAB])
def test_mixed_crash_one_anchor_in_every_order(anchor):
    from itertools import permutations
    for rows in permutations([anchor, BBC, SHORT]):
        [g] = link_incidents(rows, [], NOW)
        assert g["keys"] == sorted([anchor["eventKey"], "bbc", "short"])
        assert g["kind"] == "matched" and g["ai"] is False
        assert all(word in g["reason"] for word in ("Sharjah", "12 dead", "31 injured"))
    assert not link_incidents([BBC, SHORT], [], NOW)
    assert link_incidents([anchor, SHORT], [], NOW)[0]["kind"] == "matched"


@pytest.mark.parametrize("summary", [
    "", "Police said 31 other passengers were injured.",
    "Later details emerged. The accident killed 12 people and injured 31 others.",
    "The accident killed 11 people and injured 31 others.",
    "The accident killed 12 people and wounded 30 others.",
    "The attack killed 12 people and wounded 31 others.",
    "The accident killed 12 people and wounded 31 others in Dubai.",
    "The accident killed 12 people and wounded 31 others when two cars hit a van.",
    "The accident killed 12 people and wounded 31,000 others.",
    "The accident killed 12 people and wounded 31 others, a figure authorities denied.",
])
def test_short_crash_needs_same_tally_in_publisher_first_sentence(summary):
    short = dict(SHORT, summary=summary, why=SHORT["summary"], snippet=SHORT["summary"])
    [group] = link_incidents([short, GULF, BBC], [], NOW)
    assert set(group["keys"]) == {"gulf", "bbc"}


@pytest.mark.parametrize("changes", [
    dict(title="Dubai road accident kills 12"),
    dict(title="Sharjah crash kills 12"),
    dict(title="Sharjah road accident kills 11"),
    dict(title="Sharjah road accident kills 12, injures 30"),
    dict(title="Sharjah car accident kills 12"),
    dict(title="Sharjah road accident on Creek Road kills 12"),
    dict(t=(NOW-timedelta(hours=14)).isoformat()),
])
def test_mixed_crash_rejects_conflicting_or_incomplete_headlines(changes):
    assert not link_incidents([ARAB, dict(SHORT, **changes)], [], NOW)


def test_no_small_toll_no_transitive_crash_links_and_no_peer_conflicts():
    anchor = crash_row("a", "Sharjah truck-bus collision kills 3, injures 31", 123)
    other = crash_row("b", "Sharjah road accident kills 3, injures 31", 142)
    assert not link_incidents([anchor, other], [], NOW)
    # The generic report must not bridge two distinct crashes with the same toll.
    from itertools import permutations
    alternate = crash_row("alt", "Sharjah car-van collision kills 12, injures 31", 580)
    for rows in permutations([ARAB, alternate, SHORT]):
        assert not link_incidents(rows, [], NOW)
    # Each partial agrees with the full lead yet they conflict with each other.
    monday = dict(BBC, title=BBC["title"] + " on Monday")
    sunday = dict(SHORT, title=SHORT["title"] + " on Sunday")
    [group] = link_incidents([sunday, ARAB, monday], [], NOW)
    assert set(group["keys"]) == {"arab", "bbc"}
    [group] = link_incidents([GULF, dict(BBC, t=NOW.isoformat()),
                              dict(SHORT, t=(NOW-timedelta(hours=13)).isoformat())], [], NOW)
    assert set(group["keys"]) == {"gulf", "bbc"}


def test_named_facility_strike_creates_possible_link_without_false_cross_place_match():
    same = [
        "Drone strike hits oil terminal near Jeddah, sparking fire",
        "Projectile strikes Jeddah oil terminal causing minor damage",
    ]
    [group] = link(same, [1, 6])
    assert group["kind"] == "possible" and not group["ai"]
    assert "Jeddah" in group["reason"] and "oil terminal" in group["reason"]
    # Different places or conflicting facilities must not link.
    assert not link([same[0], "Projectile strikes Yanbu oil terminal causing minor damage"], [1, 3])
    assert not link([same[0], "Projectile strikes Jeddah refinery causing minor damage"], [1, 3])



def _notice(number=272, hours=2):
    area = "Strait of Hormuz" if number == 272 else "Central Arabian Gulf"
    place = "whilst conducting an inbound transit of the Strait of Hormuz" if number == 272 else (
        f"{66 if number == 270 else 69}NM northeast of Al Jubail causing a fire")
    return dict(title=f"UKMTO #{number} · Attack · {area}", source="UKMTO", eventKey=f"notice{number}",
                label="official", t=(NOW - timedelta(hours=hours)).isoformat(),
                url=f"https://www.ukmto.org/recent-incidents?incident=174a65d5-7e11-4e9a-b70a-6ab2e6d81{number}",
                summary=f"UKMTO received a time late report. The tanker was struck by an unknown projectile {place}.")


def _article(**changes):
    return dict(eventKey="press", source="Outlet", label="regional", t=(NOW - timedelta(hours=6)).isoformat(),
                url="https://example.com/news", title="Tanker struck by unknown projectile while transiting Hormuz: UKMTO") | changes


def test_unique_notice_is_only_a_navigation_hint():
    articles = [_article(), _notice()]
    original = deepcopy(articles)
    for rows in (articles, articles[::-1]):
        [link] = link_incidents(rows, [], NOW)
        assert link["keys"] == ["press", "notice272"]
        assert link["kind"] == "possible" and not link["ai"] and "transit" in link["reason"]
    assert articles == original
    assert not link_incidents([*articles, _article(eventKey="more")], [], NOW)
    assert not link_incidents([*articles, _article(summary="This vessel was not struck.")], [], NOW)
    assert not link_incidents([*articles, _notice(273) | {"title": "UKMTO #273 · Attack · Strait of Hormuz", "summary": _notice()["summary"]}], [], NOW)


def test_jubail_close_calls_never_default_to_latest_notice():
    lead = _article(title="Tanker struck by unknown projectile off Saudi Arabia")
    detailed = _article(title="Tanker catches fire after projectile strike off Saudi Arabia: UK maritime agency",
                        summary="All crew safe, no environmental impact reported following incident northeast of Jubail, says UKMTO")
    group = [lead, detailed, _notice(271)]
    assert not link_incidents([lead, _notice(271)], [], NOW)
    assert link_incidents(group, [], NOW)[0]["kind"] == "possible"
    assert not link_incidents(group + [_notice(270, 42)], [], NOW)
    assert not link_incidents(group + [_article()], [], NOW)
    detailed["summary"] = "UKMTO reports fire 66NM northeast of Jubail."
    assert not link_incidents(group, [], NOW)


def test_notice_relationships_require_current_direct_specific_accounts():
    notice = _notice()
    for changes in [dict(source="News"), dict(label="regional"), dict(url=notice["url"]+"&redirect=1"),
                    dict(url=notice["url"].replace("ukmto.org", "ukmto.org.example")),
                    dict(summary="UPDATE 001: UKMTO confirms the tanker was not struck. A tug was hit."),
                    dict(summary=notice["summary"]+" A second tanker was attacked.")]:
        assert not link_incidents([_article(), notice | changes], [], NOW)
    for changes in [dict(title="Tanker struck by unknown projectile while transiting Hormuz"),
                    dict(title="Two tankers struck by unknown projectiles while transiting Hormuz: UKMTO"),
                    dict(summary="The vessel made an outbound transit."), dict(label="analysis"),
                    dict(t=(NOW - timedelta(hours=9)).isoformat())]:
        assert not link_incidents([_article(**changes), notice], [], NOW)


def test_withdrawn_reports_do_not_suggest_official_notice_links():
    for summary in ("UKMTO retracts the report.", "UKMTO says there was no such incident.",
                    "UKMTO withdraws the report.", "This report was false."):
        assert not link_incidents([_article(summary=summary), _notice()], [], NOW)
