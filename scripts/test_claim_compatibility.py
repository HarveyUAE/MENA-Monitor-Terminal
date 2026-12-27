"""Stories can stay together without every report corroborating every headline."""
import claims


INTERCEPTION = "Saudi-Led Coalition Downs Two Houthi Drones In The West"
FIRES = "Iranian Navy reports two tanker fires near Strait of Hormuz"


def assert_separate_claims(left, right):
    for lead, other in ((left, right), (right, left)):
        assert claims.role(lead, other) == "related"
        assert not claims.tells(lead, other, lead)
        assert not claims.tells(lead, lead, other)


def test_strikes_do_not_corroborate_an_interception_by_the_same_coalition():
    for other in (
        "Houthis attack power transmission station in Jeddah: Saudi-led coalition",
        "Middle East latest: Houthis attack electricity substation in Jeddah, says Saudi-led coalition",
        "Houthis say Saudi-led coalition carried out 197 air raids in Sanaa, 11 governorates",
    ):
        assert_separate_claims(INTERCEPTION, other)


def test_interception_paraphrases_and_casualties_from_debris_still_match():
    for title in (
        "Yemen : Saudi-Led Coalition Intercepts 2 Houthi Drones",
        "Iran war live: Two drones launched by Houthis shot down over Saudi Arabia",
        "Saudi Arabia intercepts two Houthi drones, coalition acts against four ships",
    ):
        assert claims.role(INTERCEPTION, title) == "carries"
        assert claims.tells(INTERCEPTION, title)
    lead = "Houthi Attack Kills Two People, Injures Dozens in Riyadh"
    debris = "Two women killed, 24 injured by intercepted missile debris in Riyadh"
    assert claims.role(lead, debris) == "carries"
    assert claims.tells(lead, debris)


def test_distinct_ship_counts_are_not_interchangeable():
    other = "Iran says 4 'violating' oil tankers explode after hitting mines in Hormuz Strait"
    assert_separate_claims(FIRES, other)
    assert not claims.different_targets(FIRES, other)
    assert not claims.affected_ships("Four tanker crew injured in fires near Hormuz")
    assert not claims.affected_ships("At least two tankers hit near Hormuz")
    for title in (
        "IRGC Navy reports explosions aboard two oil tankers near Strait of Hormuz",
        "Two tankers catch fire after hitting naval mines, Iran says",
        "Iran reports fires on 2 vessels near Hormuz, four crew rescued",
        "Iran reports two tanker fires after four mines explode near Hormuz",
    ):
        assert claims.role(FIRES, title) == "carries"
        assert claims.tells(FIRES, title)
