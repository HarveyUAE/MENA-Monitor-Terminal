"""Related events can name the same actor and airport without supporting one another."""
from itertools import combinations

from claims import different_targets, role, tells
from maritime_incidents import summary_matches

EVENTS = [
    ("Hezbollah confirms death of military chief in Israeli strike", "Israel kills Hezbollah commander near Beirut"),
    ("Hezbollah supporters suspend airport blockade after Israel kills commander",
     "Following flight suspensions, Hezbollah announces end to blockade of Beirut airport road",
     "Hezbollah suspends airport blockade, confirms Israel killed top commander"),
    ("Beirut airport suspends Sunday morning flights due to Hezbollah protests",
     "Lebanese airline cancels more than 30 flights due to Hezbollah sit-in"),
    ("Beirut airport resumes flights after Hezbollah supporters end road blockade",
     "Beirut airport resumes operations after protests force dozens of flight cancellations",
     "Beirut airport reopens after Hezbollah blockade"),
]


def test_distinct_outcomes_do_not_supply_summaries_or_confirmation():
    for left, right in combinations(EVENTS, 2):
        for a in left:
            for b in right:
                for headline, body in ((a, b), (b, a)):
                    assert different_targets(headline, body)
                    assert role(headline, body) != "carries"
                    assert not tells(headline, body)
                    assert not tells(headline, headline, body)
                    assert not summary_matches(headline, body)
                    assert not summary_matches(headline, headline, body)


def test_same_outcome_and_unknown_context_are_not_conflicts():
    for group in EVENTS:
        for a, b in combinations(group, 2):
            assert not different_targets(a, b)
            assert summary_matches(a, b)
    assert not different_targets("Airport officials discuss conditions", EVENTS[0][0])
    assert different_targets("Flights cancelled at Tripoli airport", "Tripoli airport resumes flights")
