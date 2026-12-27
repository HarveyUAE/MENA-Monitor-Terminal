from datetime import datetime, timedelta, timezone
from itertools import permutations

import pytest

from competing_claims import identity, pairs


WHEN = datetime(2026, 12, 24, 18, 58, tzinfo=timezone.utc)
CLAIM = "Death toll rises to three in airstrike on Iraq’s Jurf Al-Sakhr"
CHALLENGE = "Iraq finds no evidence of Jurf al-Sakhar airstrike"


def report(n, title, hours=0):
    return dict(title=title, source=f"Paper {n}", url=f"https://{n}.example/news",
                grade="C3", label="regional", _ts=WHEN + timedelta(hours=hours))


@pytest.mark.parametrize("claim,challenge,scope", [
    (CLAIM, CHALLENGE, "Reported airstrike"),
    ("Airstrike on Iraq's Ain al-Asad air base", "Iraq rules out airstrike at Ayn Al Asad airbase", "Reported airstrike"),
    ("Airstrike on Al Udeid airbase", "Qatar finds no evidence of Al-Udeid airbase airstrike", "Reported airstrike"),
    ("Iran closes Strait of Hormuz", "Iran denies closing the Strait of Hormuz", "Closure"),
    ("Iraq halts oil exports via Turkey", "Iraq denies halting oil exports via Turkey", "Export halt"),
    ("Saudi Arabia intercepts two Houthi drones", "Saudi Arabia failed to intercept 2 Houthi drones", "Interception"),
    ("UKMTO #267: Tanker hit by mine", "UKMTO #267: Tanker hit by a missile, not a mine", "Cause of tanker damage"),
])
def test_pair_binds_both_urls_and_requires_no_clock_for_identity(claim, challenge, scope):
    a = report(1, claim)
    b = report(2, challenge, 1)
    row = dict(a, claimRole="reacts")
    del row["_ts"]
    assert identity(row) == identity(a)
    assert identity(a)[0] == identity(b)[0] and identity(a)[1] is False and identity(b)[1] is True
    pair = dict(scope=scope, claim=a["url"], challenge=b["url"])
    assert pairs([b, a]) == pairs([a, b]) == {a["url"]: pair, b["url"]: pair}


def test_multiple_reports_do_not_restore_confirmation_through_a_new_lead():
    reports = [report(1, CLAIM), report(2, CHALLENGE, 10), report(3, "Airstrike in Jurf al-Sakhr", 2),
               report(4, "Iraq rules out airstrike in Jurf Al-Sakhar", 16)]
    expected = pairs(reports)
    assert set(expected) == {r["url"] for r in reports}
    for sequence in permutations(reports):
        assert pairs(sequence) == expected
    assert expected[reports[2]["url"]]["challenge"] == reports[1]["url"]


@pytest.mark.parametrize("other", [
    "US Says It Did Not Strike Jurf al-Sakhar, Iraqi Security Source Tells AFP",
    "Iraqi Intelligence Document Rules Out Airstrike on Two Vehicles in Jurf Al-Sakhar",
    "Iraq cannot confirm airstrike in Jurf Al-Sakhr",
    "Iraq confirms Jurf Al-Sakhr explosion, cause remains unknown",
    "Iraq finds no evidence of US airstrike in Jurf al-Sakhr",
    "Iraq finds no evidence of Jurf al-Sakhar airstrike last week",
    "Iraq finds no evidence of airstrike on Erbil International Airport",
    "Qatar rules out airstrike in Jurf al-Sakhr",
])
def test_ambiguous_or_different_claims_are_not_challenges(other):
    assert not pairs([report(1, CLAIM), report(2, other, 1)])


def test_reject_ambiguous_multiple_incidents_and_unreliable_or_identical_sources():
    a, b = report(1, CLAIM), report(2, CHALLENGE, 10)
    assert not pairs([a, b, report(3, CLAIM, 24)])
    for invalid in (dict(b, label="state"), dict(b, grade="D4"), dict(b, reportingOrigin=a["source"]),
                    dict(b, url=a["url"]), dict(b, _ts=WHEN - timedelta(hours=1)),
                    dict(b, _ts=WHEN + timedelta(hours=19)), dict(b, url="http://unverified.example/"),
                    dict(b, digestEligible=False)):
        assert not pairs([a, invalid])


@pytest.mark.parametrize("left,right", [
    ("Saudi Arabia intercepts two Houthi drones", "Saudi Arabia failed to intercept three Houthi drones"),
    ("Saudi Arabia intercepts two Houthi drones", "Saudi Arabia failed to intercept two Iranian drones"),
    ("Iraq halts oil exports via Turkey", "Iraq denies halting oil exports via Hormuz"),
    ("Iran may close Strait of Hormuz", "Iran denies closing Strait of Hormuz"),
    ("Two tankers hit mines near Hormuz", "Two tankers hit by missiles, not mines near Hormuz"),
    ("UKMTO #267: Tanker hit by mine", "UKMTO #268: Tanker hit by a drone, not a mine"),
])
def test_target_route_and_actor_must_match(left, right):
    assert not pairs([report(1, left), report(2, right, 1)])


def test_early_denial_cannot_attach_to_later_claim_even_with_a_second_challenge():
    early, claim, late = report(1, CHALLENGE, -1), report(2, CLAIM), report(3, CHALLENGE, 1)
    result = pairs([claim, early, late])
    assert early["url"] not in result
    assert result[claim["url"]]["challenge"] == late["url"]
