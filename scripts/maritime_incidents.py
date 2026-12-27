"""Incident-location checks shared by feed clustering and publisher summaries."""
import re
from functools import lru_cache


VESSEL = re.compile(r"\b(?:tankers?|vessels?|ships?|freighters?|bulk carriers?)\b", re.I)
INCIDENT = re.compile(r"\b(?:hit|struck|projectiles?|attack\w*|targeted|colli\w*|grounded|seized|fires?|explosions?|explod(?:e[ds]?|ing))\b", re.I)
# Country tags include publishers, officials and flag states. Use incident
# locations in the wording instead, and keep aliases for the same coast together.
PLACES = {
    "iraq": r"(?:(?:off|near|in|at|of|ne|nw|se|sw)\s+(?:the\s+)?iraq\b|iraqi coast|\b(?:al[- ]?)?faw\b|\b(?:umm qasr|basra)\b)",
    "uae": r"(?:(?:off|near|in|at|of)\s+(?:the\s+)?(?:uae|united arab emirates)\b|(?:uae|emirati) coast|\b(?:khor\s*fakkan|fujairah|jebel ali)\b)",
    "saudi": r"(?:(?:off|near|in|at|of)\s+saudi arabia\b|saudi coast|\b(?:(?:al[- ]?)?jub(?:ai|ay)l|jaz[ai]n|yanbu|ras tanura)\b)",
    "oman": r"(?:(?:off|near|in|at)\s+oman\b|omani coast|\b(?:duqm|sohar|salalah)\b)",
    "iran": r"(?:(?:off|near|in|at)\s+iran\b|iranian coast|\b(?:bandar abbas|kharg island)\b)",
    "hormuz": r"(?:(?:transit(?:s|ing|ed)?|cross(?:es|ing|ed)?|through|in|near|off|at|within|inside|transit of|(?:east|west) of)\s+(?:the\s+)?(?:strait of )?hormuz|(?:strait of hormuz|hormuz strait)(?=:))\b",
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
    if not a or not b:
        return False
    # A strait transit can also be described from a neighbouring coast.
    if a == {"hormuz"} or b == {"hormuz"}:
        return bool((a | b) & {"iraq", "saudi", "yemen"})
    return a.isdisjoint(b)


# "GCC Secretary-General condemns..." must not carry a summary of what the UAE said. Keep in step with wire-clusters.js.
STATEMENT = re.compile(r"^(.{2,60}?)\s+(?:strongly |firmly |again )?(?:condemns?|condemned|denounces?|slams?|welcomes?|deplores?)\b", re.I)
SPEAKER_FILLER = {"the", "and", "of", "for", "general", "secretary", "minister", "ministry", "foreign", "president", "council", "former", "ex"}


def statement_speaker(headline):
    match = STATEMENT.match(str(headline or "").strip())
    return {w for w in re.findall(r"[a-z]+", match[1].lower()) if len(w) > 1} - SPEAKER_FILLER if match else set()


def summary_matches(headline, text, report_title=""):
    """Reject excerpts about another incident, even within the same article."""
    if re.match(r"^\s*(?:\[\s*)?(?:editor['’]s\s+note\s*:\s*)?follow\b[^.!?]{0,90}\blive[ -]?blog\b", text, re.I):
        return False
    speaker = statement_speaker(headline)
    if speaker and report_title and report_title.strip().lower() != str(headline).strip().lower() and not (
            speaker & set(re.findall(r"[a-z]+", str(text).lower()))):
        return False
    places = incident_locations(headline)
    if not places:
        return True
    reported = incident_locations(report_title) if report_title else places
    # A conflict roundup can mention the ship only in passing, after an unrelated lead.
    body_text = re.sub(r"\b(Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.(?=\s+\d{1,2}\b)", r"\1", text, flags=re.I)
    intro = re.split(r"[.!?](?:\s|$)|\b(?:following|after|amid|in the wake of)\b", body_text, 1, re.I)[0]
    if not (VESSEL.search(intro) or re.search(r"\b(?:crews?|seafarers?|sailors?|ukmto|maritime|shipping)\b", intro, re.I)
            or locations(intro) & places):
        return False
    described = locations(text)
    return bool(places & reported) and described <= places
