"""Publisher datelines establish shared reporting. Citations do not."""
from fetch_feeds import reporting_origin


def test_wire_datelines_and_explicit_credits():
    for lead, wire in (
        ("Tel Aviv, Israel AP — Israeli police reported violence", "Associated Press"),
        ("BEIRUT (AP) — A statement", "Associated Press"),
        ("By The Associated Press", "Associated Press"),
        ("<b>By AFP</b> &mdash; Report", "AFP"),
        ("By Jane Smith, Reuters — A statement", "Reuters"),
        ("Dec 27 (Reuters) - Oil rose", "Reuters"),
        ("By Elwely Elwelly DUBAI, Dec 27 (Reuters) - Iran plans to spend more", "Reuters"),
        ("By Feras Dalatey, Nayera Abdallah, Eman Abouhassira and Maayan Lubell BEIRUT/JERUSALEM, Dec 27 (Reuters) - Israel carried out strikes", "Reuters"),
    ):
        assert reporting_origin("Local Paper", lead) == wire, lead
    assert reporting_origin("AP News (via Google News)", "") == "Associated Press"
    assert reporting_origin("Reuters World", "") == "Reuters"


def test_mentions_do_not_establish_syndication():
    for lead in ("Reuters reports a rise in prices", "Reuters-backed research", "AFP said talks ended",
                 "Associated Press reporters visited Beirut", "According to Reuters — oil rose",
                 "An official told Reuters — talks ended", "“Reuters reports a strike,” said the minister",
                 "Another outlet (Reuters) - cited by local media", "Photo AP — Oil rig",
                 "Officials told reporters (AP) — talks will resume"):
        assert not reporting_origin("Local Paper", lead), lead
