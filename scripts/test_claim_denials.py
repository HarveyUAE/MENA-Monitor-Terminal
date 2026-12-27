"""Keep competing reports together without crediting one as support for the other."""
import pytest

import claims
from fetch_feeds import conflict


@pytest.mark.parametrize("a,b,opposed", [
    ("Saudi Arabia intercepts two Houthi drones", "Saudi Arabia failed to intercept two Houthi drones", True),
    ("Saudi Arabia intercepts two Houthi drones", "Two Houthi drones were not intercepted by Saudi Arabia", True),
    ("Drone strike kills three in Baghdad", "No casualties after drone strike in Baghdad", True),
    ("Iran closes Strait of Hormuz", "Iran denies closing Strait of Hormuz", True),
    ("Iraq halts oil exports via Turkey", "Iraq denies halting oil exports via Turkey", True),
    ("Iran attacks US base in Qatar", "Iran denies attacking US base in Qatar", True),
    ("Iran closes Strait of Hormuz", "Iran cannot confirm closure of Strait of Hormuz", False),
    ("Drone strike kills three in Baghdad", "Officials unable to verify deaths in Baghdad drone strike", False),
    ("Iran attacks US base in Qatar", "Iran attack on US base in Qatar could not be independently verified", False),
])
def test_opposing_or_unverified_claims_do_not_lend_support(a, b, opposed):
    for lead, other in ((a, b), (b, a)):
        assert not conflict(lead, other)
        assert claims.contradicts(lead, other) is opposed
        assert claims.role(lead, other) == "related"
        assert not claims.tells(lead, other)
        assert not claims.tells(lead, lead, other)


def test_denial_has_to_concern_the_claim_itself():
    for lead, other in (
        ("Iran attacks US base in Qatar", "Iran attacks US base in Qatar, no casualties reported"),
        ("Iran attacks US base in Qatar", "Iran denies casualties after attacking US base in Qatar"),
        ("Saudi Arabia intercepts drones", "Saudi Arabia failed to intercept missiles"),
        ("Drone strike causes no casualties", "No casualties reported after drone strike"),
    ):
        assert not claims.contradicts(lead, other)
