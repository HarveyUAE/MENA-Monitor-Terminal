"""Incident-location checks shared by feed clustering and publisher summaries."""
import re
from functools import lru_cache


VESSEL = re.compile(r"\b(?:tankers?|vessels?|ships?|freighters?|bulk carriers?)\b", re.I)
INCIDENT = re.compile(r"\b(?:hit|struck|projectiles?|attack\w*|targeted|colli\w*|grounded|seized|fire|explosion)\b", re.I)
# Country tags include publishers, officials and flag states. Use incident
# locations in the wording instead, and keep aliases for the same coast together.
PLACES = {
    "iraq": r"(?:(?:off|near|in|at|of|ne|nw|se|sw)\s+(?:the\s+)?iraq\b|iraqi coast|\b(?:al[- ]?)?faw\b|\b(?:umm qasr|basra)\b)",
    "uae": r"(?:(?:off|near|in|at|of)\s+(?:the\s+)?(?:uae|united arab emirates)\b|(?:uae|emirati) coast|\b(?:khor\s*fakkan|fujairah|jebel ali)\b)",
    "saudi": r"(?:(?:off|near|in|at|of)\s+saudi arabia\b|saudi coast|\b(?:jaz[ai]n|yanbu|ras tanura)\b)",
    "oman": r"(?:(?:off|near|in|at)\s+oman\b|omani coast|\b(?:duqm|sohar|salalah)\b)",
    "iran": r"(?:(?:off|near|in|at)\s+iran\b|iranian coast|\b(?:bandar abbas|kharg island)\b)",
    "yemen": r"(?:(?:off|near|in|at)\s+yemen\b|yemeni coast|\b(?:hodeidah|mukalla)\b)",
}
PLACE_PATTERNS = {name: re.compile(r"\b" + pattern, re.I) for name, pattern in PLACES.items()}


@lru_cache(maxsize=4096)
def locations(text):
    return frozenset(name for name, pattern in PLACE_PATTERNS.items() if pattern.search(text))


def is_incident(text):
    return bool(VESSEL.search(text) and INCIDENT.search(text))


@lru_cache(maxsize=4096)
def incident_locations(title):
    return locations(title) if is_incident(title) else frozenset()


def location_conflict(left, right):
    a, b = incident_locations(left), incident_locations(right)
    return bool(a and b and a.isdisjoint(b))


def summary_matches(headline, text, report_title=""):
    """Reject excerpts about another incident, even within the same article."""
    places = incident_locations(headline)
    if not places:
        return True
    reported = incident_locations(report_title) if report_title else places
    described = locations(text)
    return bool(places & reported) and described <= places
