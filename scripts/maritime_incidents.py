"""Incident-location and outcome checks shared by feed clustering and publisher summaries."""
import re
from functools import lru_cache

from incident_sites import site_conflict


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


# A shared actor or venue can tie distinct events together. Compare the lead
# action only, so context ("flights resume after a blockade") cannot join them.
# Keep in step with namedOutcome in wire-clusters.js.
@lru_cache(maxsize=8192)
def named_outcome(text):
    intro = re.split(r"[.!?;](?:\s|$)", text.lower(), 1)[0]
    intro = re.sub(r"^(?:following|after|amid) [^,]+,\s*", "", intro)
    lead = re.split(r"\s(?:following|after|amid|due to|because of|in the wake of)\s", intro, 1)[0]
    person = re.search(r"\b(?:commanders?|chief of staff|military (?:chief|leader|official)|senior (?:military )?leader)\b", lead)
    if person and re.search(r"\b(?:kill\w*|dead|death|slain|assassinat\w*|target\w*|strikes?|airstrikes?|struck|hits?)\b", lead):
        if not re.search(r"\b(?:blockad\w*|flights?|sit[ -]ins?)\b", lead[:person.start()]):
            return "personnel", ""
    flights = re.search(r"\b(?:flights?|air traffic|flight operations)\b", lead)
    airport = re.search(r"\bairports?\b", intro)
    access = re.search(r"\b(?:roads?|blockad\w*|sit[ -]ins?)\b", lead)
    if airport and access and (not flights or access.start() < flights.start()) and \
            re.search(r"\b(?:block\w*|sit[ -]ins?|protest\w*|clos\w*|reopen\w*|open\w*)\b", lead):
        return "access", ""
    resumed = re.search(r"\b(?:resum\w*|reopen\w*|restart\w*|restor\w*)\b", lead)
    halted = re.search(r"\b(?:suspend\w*|suspensions?|halt\w*|cancel\w*|grounded|delays?|delayed)\b", lead)
    if (flights or airport and re.search(r"\b(?:operations|reopen\w*)\b", lead)) and (resumed or halted):
        return "flights", "" if resumed and halted else "resumed" if resumed else "disrupted"
    # A later offensive can mention a commander's death as background.
    # An attack on the commander in the main clause takes precedence above.
    wave = re.search(r"\b(?:(?:wave|series|barrage) of|fresh|renewed) (?:air[ -]?)?(?:strikes|attacks|raids)\b", lead)
    strike = re.search(r"\b(?:(?:air[ -]?)?strikes?|struck|pounds?|pounded|bombs|bombed|hits|attacks)\b", lead)
    if wave or strike and (re.search(r"\b(?:air[ -]?)?strikes on (?:\w+ ){0,3}targets\b", lead)
                           or re.search(r"\b(?:after|following)\b[^.!?]{0,100}\b(?:kill\w*|death|assassinat\w*)\b[^.!?]{0,80}\b(?:commander|military chief)\b", intro)):
        planned = re.search(r"\b(?:(?:will|could|may|plans? to|prepares? to|set to|vows? to) (?:soon |also )?(?:launch|carry out|conduct|strike|hit|attack|pound|bomb|begin|start|target)|threatens?|warns? of)\b", lead[:(wave or strike).end()])
        return "offensive", "planned" if planned else "reported"
    return "", ""


# A named speaker is not necessarily the target. Require a title directly
# attached to the organization, or explicit wording about its own personnel.
# Keep in sync with leaderGroup in wire-clusters.js.
GROUP = r"(?:hamas|(?:kata[\u2019\x27]?[ie]b )?h[ei]zb[aou]?ll?ah)"
ROLE = (r"(?:(?:top|senior|military|political|armed wing|operations?|west bank|gaza|deputy|security) ){0,4}"
        r"(?:commanders?|chiefs?(?: of staff)?|leaders?|officials?|heads?|secretary[ -]general)")
PERSON = re.compile(
    rf"\b({GROUP})(?:['’]s?)? (?:"
    rf"(?:(?:confirms?|announces?|reports?|says?) (?:the )?(?:(?:killing|assassination|death) of )?(?:its )?|"
    rf"(?:holds?|held) (?:a )?funeral for (?:its )?)?{ROLE})\b"
    rf"|\b(?:commander|leader|head|chief(?: of staff)?) of (?:the )?({GROUP})\b")
TARGETING = re.compile(r"\b(?:kill\w*|dead|death|dies?|died|slain|assassinat\w*|target\w*|strikes?|airstrikes?|"
                       r"struck|hits?|survives?|survived|alive|unharmed|escapes?|escaped|eliminat\w*|slaying|funeral)\b")


@lru_cache(maxsize=8192)
def leader_group(text):
    intro = (text or "").lower().replace("u.s.", "us")
    intro = re.split(r"[.!?;](?:\s|$)", intro, 1)[0]
    intro = re.sub(r"^(?:following|after|amid) [^,]+,\s*", "", intro)
    lead = re.split(r"\s(?:following|after|amid|due to|because of|in the wake of)\s", intro, 1)[0]
    if not TARGETING.search(lead) or re.search(rf"\b{GROUP} (?:and|&) {GROUP}\b", lead):
        return ""
    if re.search(r"\b(?:assassination (?:fears?|threats?|plots?)|fears? of (?:an? )?(?:israeli )?assassination)\b", lead):
        return ""
    groups = set()
    for match in PERSON.finditer(lead):
        if re.match(r" (?:says?|said|confirms?|announces?|condemns?|reports?|warns?|denies|claims?)\b", lead[match.end():]):
            continue
        if lead[match.end():].startswith(":") and not TARGETING.search(lead[:match.end()]):
            continue
        group = match[1] or match[2]
        groups.add("hamas" if group == "hamas" else "kataib" if group.startswith("kata") else "hezbollah")
    return next(iter(groups)) if len(groups) == 1 else ""


DEATH = re.compile(r"\b(?:kill\w*|dead|death|dies?|died|slain|assassinat\w*|eliminat\w*|slaying|funeral)\b", re.I)


@lru_cache(maxsize=8192)
def _leader_outcome(text):
    intro = re.split(r"[.!?;](?:\s|$)", (text or "").lower().replace("u.s.", "us"), 1)[0]
    # Require the death to attach to the leader. A death word elsewhere
    # can describe civilians, guards, or casualties reported by the leader.
    person = False
    for match in PERSON.finditer(intro):
        person = True
        prefix, tail = intro[:match.start()], intro[match.end():]
        if re.match(r"(?: was| is| has| remains)? (?:survives?|survived|escapes?|escaped|unharmed|alive|not killed)\b", tail):
            return "survived"
        if re.match(r"(?: was| is| has been)? (?:(?:targeted|struck|hit) and )?(?:killed|dead|slain|eliminated|assassinated|dies|died)\b", tail):
            return "dead"
        # "Name, head of X's headquarters in the West Bank, had been killed."
        # Keep the complement bounded so a subordinate casualty cannot supply the verb.
        if (prefix.endswith(", ") and match[0].startswith(("head of ", "chief of ", "commander of "))
                and re.match(r"['’]s (?:headquarters|operations|military wing)(?: in (?:the west bank|gaza|lebanon))?, "
                             r"(?:was|has been|had been) (?:killed|slain|assassinated)\b", tail)):
            return "dead"
        if re.match(r" (?:kills?|killed) him\b", tail):
            return "dead"
        if (re.search(r"\b(?:kills?|killed|killing|assassinated|eliminated|(?:killing|death|assassination|elimination) of|funeral for) (?:an? |the )?(?:senior |top )?$", prefix)
                or re.search(r"\b(?:(?:killing|death|assassination) of|funeral for) ", match[0])
                or re.match(r"['’]s (?:funeral|death|killing|assassination)\b", tail)):
            return "dead"
    if not person and DEATH.search(intro):
        return "dead"
    return "unclear" if TARGETING.search(intro) else ""


def leader_outcome_mismatch(headline, text):
    """Bystander casualties or a strike alone cannot establish a leader's death."""
    if not leader_group(headline):
        return False
    claim, report = _leader_outcome(headline), _leader_outcome(text)
    return bool(claim and report and claim != report and "dead" in (claim, report))


def leader_conflict(left, right):
    a, b = leader_group(left), leader_group(right)
    return bool(a and b and a != b)


def outcome_conflict(left, right):
    if leader_conflict(left, right):
        return True
    a, phase = named_outcome(left or "")
    b, other = named_outcome(right or "")
    return bool(a and b and (a != b or phase and other and phase != other))


def summary_matches(headline, text, report_title=""):
    """Reject excerpts about another incident, even within the same article."""
    if re.match(r"^\s*(?:\[\s*)?(?:editor['’]s\s+note\s*:\s*)?follow\b[^.!?]{0,90}\blive[ -]?blog\b", text, re.I):
        return False
    if site_conflict(headline, text) or site_conflict(headline, report_title) or site_conflict(report_title, text):
        return False
    if leader_outcome_mismatch(headline, text) or leader_outcome_mismatch(headline, report_title):
        return False
    if leader_conflict(report_title, text) or outcome_conflict(headline, text) or outcome_conflict(headline, report_title):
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
