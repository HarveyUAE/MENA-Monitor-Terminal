from fetch_feeds import new_fact_at


def at(*titles):
    """The place in the list of the report that last added a fact."""
    return int(new_fact_at([dict(title=title, t=f"{n:02d}") for n, title in enumerate(titles)]))


def test_condemnations_and_repeats_add_nothing():
    assert at("Drones target Kuwait", "Kuwait blames Iraqi militias for drone attacks", "Kataib Hezbollah claims attack on US base in Kuwait",
              "UAE strongly condemns drone attacks on Kuwait", "Iraq's Kataib Hezbollah claims Thursday attack on Kuwait",
              "Arab states condemn attack that killed 3 in Kuwait") == 2


def test_a_toll_a_claim_and_a_reopening_are_new():
    assert at("Strike on Ras Isa port", "Two killed in strike on Ras Isa port") == 1
    assert at("Two killed in strike on Ras Isa port", "Death toll in Ras Isa strike reaches 5") == 1
    assert at("Kuwait airport closed after attack", "Kuwait airport reopens") == 1
    assert at("Two killed in strike", "2 killed in strike on port") == 0      # the same figure in digits


def test_a_date_is_not_a_figure():
    assert at("Kuwait blames militias for attack", "Kuwait blames militias for 24 December attack", "Kuwait: Dec 24 attack blamed on militias, day 301") == 0
