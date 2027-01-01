"""Which reports carry a headline's claim.

A story groups reports that belong together. That is not the same as saying one thing: a strike, the condemnations of it
and a second strike the same day can share a group. Two questions are answered here, from wording alone:

* ``supports(headline, text)``: does this text report what the headline says?
* ``role(lead, row)``: does a report in the group carry the lead's claim, react to it, or tell another part of the story?
Nothing here decides whether a claim is true. Rules read headlines and publisher excerpts, so they can miss a paraphrase; a
miss lowers a count or leaves a summary out, and never adds one.
"""
import re
from functools import lru_cache

from incident_sites import site_conflict
from maritime_incidents import leader_conflict, outcome_conflict, statement_speaker, leader_outcome_mismatch
from news_evidence import alignment_terms
from news_index import NUMBER_WORDS, stated_counts

# Words for one thing. A headline says "tanker hit", the report says "vessel struck".
FAMILIES = (
    ("vessel", r"(?:super)?tankers?|vessels?|ships?|freighters?|carriers?|tugs?|boats?|sailors?|seafarers?|crew|shipping"),
    ("attack", r"attack\w*|str(?:ike|ikes|uck|iking)|airstrikes?|hit|hits|hitting|bomb\w*|raid\w*|shell(?:s|ed|ing)|assault\w*|aggression|under fire|gunfire|shots?|shoot\w*|incursion"),
    ("aimed", r"target(?:s|ed|ing)?|launch\w*|fired|fires (?:at|on|missiles?|rockets?|drones?)"),
    ("blast", r"explo\w+|blasts?|detonat\w*|fires?|ablaze|alight|burn\w*|blaze"),
    ("stopped", r"intercept\w*|down(?:s|ed)|(?:forces|brings?|brought) down|destroy\w*|shot down|shoots? down|repel\w*|thwart\w*|foil\w*|neutrali[sz]\w*|respond\w* to (?:hostile )?(?:\w+ (?:and )?){0,2}(?:drones?|missiles?|threats?)"),
    ("killed", r"kill\w*|dead|die[sd]?|dying|deaths?|deadly|slain|martyr\w*|fatal\w*|casualt\w*|murder\w*|lives"),
    ("wounded", r"wound\w*|injur\w*|hurt"),
    ("missing", r"missing"),
    ("damaged", r"damag\w*"),
    ("mine", r"(?:naval |sea )?mines?|minelaying"),
    ("drone", r"drones?|uavs?|unmanned"),
    ("missile", r"missiles?|rockets?|projectiles?"),
    ("condemn", r"condemn\w*|denounc\w*|deplor\w*|slams?|slammed"),
    ("threat", r"threat\w*|warn\w*|vow\w*|ultimatum|deadline"),
    ("arrest", r"arrest\w*|detain\w*|detention|custody|captur\w*"),
    ("seize", r"seiz\w*|hijack\w*|confiscat\w*|impound\w*|board(?:ed|ing)"),
    ("protest", r"protest\w*|rall(?:y|ies|ied)|demonstrat\w*|march(?:es|ed)?|unrest|riot\w*"),
    ("talks", r"talks?|meet(?:s|ing|ings)?|met|negotiat\w*|discuss\w*|summit|mediat\w*|dialogue|consult\w*"),
    ("delegation", r"delegations?|envoys?|emissar\w*|visit\w*|arriv\w*|travel(?:s|led)?|heads? to|sends?|sent|dispatch\w*"),
    ("deal", r"deals?|agree\w*|accords?|pacts?|treat(?:y|ies)|sign(?:s|ed)?|memorandum"),
    ("truce", r"ceasefires?|cease-fires?|truces?|pause[sd]?"),
    ("sanctions", r"sanction\w*|designat\w*|blacklist\w*|asset freeze|ofac"),
    ("alert", r"alert|readiness|mobili[sz]\w*|deploy\w*|reinforc\w*|tighten\w* security|security tightened"),
    ("deny", r"den(?:y|ies|ied|ial)|reject\w*|refut\w*|dismiss\w*|disput\w*"),
    ("closed", r"clos(?:e|es|ed|ing|ure)|shut\w*|suspend\w*|halt\w*|blockad\w*|block(?:s|ed|ing)?"),
    ("reopen", r"reopen\w*|resum\w*|restor\w*"),
    ("price", r"prices?|falls?|fell|drops?|dropped|rises?|rose|slips?|slid|gains?|jump\w*|surg\w*|tumbl\w*"),
    ("oil", r"oil|crude|brent|wti|petroleum"),
    ("gas", r"gas|lng"),
    ("daesh", r"daesh|isis|isil|islamic state"),
    ("plot", r"plots?|plott\w*|cells?"),
    ("peacekeepers", r"peacekeep\w*|unifil|undof"),
    ("shutdown", r"shutdowns?"),
    ("vote", r"votes?|voted|voting|elect\w*|ballots?|parliament\w*|knesset"),
    ("assassinate", r"assassinat\w*"),
    ("houthi", r"houthis?|ansar allah"),
    ("militia", r"militias?|factions?|armed groups?|kata[’']?[iye]+b hezbollah|kata[’']?[iye]+b|iraqi hezbollah"),
    ("coalition", r"coalition"),
    ("rsf", r"rsf|rapid support forces"),
    ("guards", r"irgc|revolutionary guards?(?: corps)?|quds force"),
    ("police", r"police|security forces|troops|army|military|forces|navy|air defen[cs]es?|soldiers?"),
)
# Places and nationalities. A country alone says little, so it weighs less than what happened.
COUNTRIES = (
    ("iran", r"iran\w*|tehran"), ("iraq", r"iraq\w*|baghdad"), ("saudi", r"saudis?(?: arabian?)?|kingdom"), ("yemen", r"yemen\w*|sana[’']?a"),
    ("uae", r"uae|emirat\w*|abu dhabi"), ("kuwait", r"kuwait\w*"), ("qatar", r"qatar\w*|doha"), ("bahrain", r"bahrain\w*|manama"),
    ("oman", r"oman\w*|muscat"), ("israel", r"israel\w*|idf"), ("lebanon", r"leban\w*|beirut"), ("syria", r"syria\w*|damascus"),
    ("palestine", r"palestin\w*|gazan?s?|west bank|hamas"), ("egypt", r"egypt\w*|cairo"), ("jordan", r"jordan\w*|amman"), ("sudan", r"sudan\w*|khartoum"),
    ("ethiopia", r"ethiopia\w*|addis ababa"), ("turkey", r"t[uü]rk\w*|ankara|istanbul"), ("libya", r"liby\w*|tripoli"),
    ("us", r"u\.?s\.?(?: military)?|american?s?|washington|trump|white house|pentagon|centcom"),
)
# Named places that make a report about one incident and not another in the same country.
SITES = (
    ("riyadh", "riyadh"), ("jeddah", "jeddah"), ("jazan", "ja[zs][ai]n|jizan"), ("yanbu", "yanbu"), ("jubail", "jubail"), ("eastern-province", "eastern (?:province|saudi arabia|region)"),
    ("taiz", "tai[’']?zz?"), ("sanaa", "sana[’']?a"), ("hodeidah", "hodeid\\w+|hudaydah"), ("ras-isa", "ras[ -]?[ei]?i?sa"), ("aden", "aden"), ("marib", "marib"),
    ("basra", "basrah?"), ("erbil", "erbil"), ("jurf", "jurf\\b.{0,12}\\w+"), ("sohar", "sohar"), ("shinas", "shinas"), ("fujairah", "fujairah|khor ?fakkan"),
    ("sharjah", "sharjah"), ("dubai", "dubai"), ("ras-laffan", "ras laffan"), ("beirut", "beirut"), ("gaza", "gazan?s?"), ("west-bank", "west bank|nablus|jenin|hebron|ramallah"),
    ("damascus", "damascus"), ("aleppo", "aleppo"), ("golan", "golan"), ("tel-aviv", "tel aviv"), ("jerusalem", "jerusalem"), ("darfur", "darfur|fasher"), ("khartoum", "khartoum"),
    ("isfahan", "isfahan"), ("natanz", "natanz"), ("bandar-abbas", "bandar abbas"), ("kharg", "kharg"), ("tripoli", "tripoli"), ("benghazi", "benghazi"), ("sinai", "sinai"),
    ("pakistan", "pakistan\\w*|khyber"),
)
# The country a named place lies in, to tell a paragraph about Gaza from one about Iraq.
WHERE = {"saudi": "riyadh jeddah jazan yanbu jubail eastern-province", "yemen": "taiz sanaa hodeidah ras-isa aden marib", "iraq": "basra erbil jurf",
         "oman": "sohar shinas", "uae": "fujairah sharjah dubai", "qatar": "ras-laffan", "lebanon": "beirut", "palestine": "gaza west-bank",
         "syria": "damascus aleppo golan", "israel": "tel-aviv jerusalem golan", "sudan": "darfur khartoum", "libya": "tripoli benghazi",
         "iran": "isfahan natanz bandar-abbas kharg", "egypt": "sinai"}
_FAMILY = [(name, re.compile(r"\b(?:" + words + r")\b", re.I)) for name, words in FAMILIES]
_COUNTRY = [(name, re.compile(r"\b(?:" + words + r")(?!\w)", re.I)) for name, words in COUNTRIES]
_SITE = [(name, re.compile(r"\b(?:" + words + r")\b", re.I)) for name, words in SITES]
FILLER = frozenset("""
middle east gulf region regional latest live updates news report reported reports say says said saying claim claims claimed statement official officials source sources
minister ministry prime foreign president leader government authorities spokesman spokesperson agency media state local new day days week month year today friday saturday sunday
monday tuesday wednesday thursday december november january near off coast amid after over from with into its their near area first second third fourth another least
one two three four five six seven eight nine ten eleven twelve dozens hundreds thousands tens people person civilians group backed aligned linked pro
for his her out has have was were all any who not but its him she they them time make made take taken set sets still now also just get gets two use used per via
more than most over under top high level key big major say comes come came amid video photos watch daily world ahead another several many vehicles cars says
""".split())

# A clause after these words is background or a second story, not the headline's claim.
SECOND_CLAUSE = re.compile(r"\s*(?:,\s*)?\b(?:as|while|amid|amidst|even as|despite|after|following|days? after|hours after|ahead of|before)\s+(?=(?:\S+\s+){2,}\S).*$|;\s.*$", re.I)
OPENING = re.compile(r"^(?:middle east (?:war|crisis|conflict|latest)|iran war|gulf crisis|breaking|update \d*|live|exclusive|report|coalition)\s*(?:update[^:]*)?:\s*", re.I)


def main_clause(headline):
    """The headline's own claim: "Houthis say they targeted X as strikes kill seven in Y" claims X."""
    text = OPENING.sub("", str(headline or "")).strip()
    main = SECOND_CLAUSE.sub("", text).strip(" ,;:-")
    return main if len(main.split()) >= 4 else text


@lru_cache(maxsize=16384)
def ideas(text):
    """(what happened and to what, named places, countries) in a text."""
    text = str(text or "")
    what, rest = set(), text
    for name, pattern in _FAMILY:
        if pattern.search(text):
            what.add(name)
            rest = pattern.sub(" ", rest)
    # "Tanker targeted by drone" is an attack. "Coalition intercepts drone targeting Riyadh" is not the coalition's.
    if "aimed" in what:
        what = what - {"aimed"} | ({"attack"} if "stopped" not in what else set())
    sites = {name for name, pattern in _SITE if pattern.search(text)}
    countries = {name for name, pattern in _COUNTRY if pattern.search(text)}
    for _, pattern in (*_SITE, *_COUNTRY):
        rest = pattern.sub(" ", rest)
    what |= {w for w in alignment_terms(rest) if w not in FILLER and len(w) > 2}
    return frozenset(what), frozenset(sites), frozenset(countries)


EXPLOSION = re.compile(r"\b(?:explo|blast|detonat)", re.I)


# "US, Israel launch joint airstrikes on Iran": who struck is the news. A report that explosions were heard does not tell that.
# In "Tanker struck off Oman" and "Three dead in car bomb" nobody is named for it.
STRIKER = re.compile(r"^[^:;]{2,60}?\b(?:launch\w*|(?:strikes?|struck|attack(?:s|ed)?|(?<!car )(?<!truck )bomb(?:s|ed)?|hits?|pound(?:s|ed)?|raid(?:s|ed)?"
                     r"|shell(?:s|ed)|target(?:s|ed)?|carr(?:y|ies|ied) out|conduct(?:s|ed)?)\b(?!\s+(?:by|in|off|near|at|with|on|amid|(?:a )?mines?)\b))", re.I)
PARTIES = {"houthi", "militia", "coalition", "guards", "hezbollah", "hamas", "rsf"}
STRUCK = re.compile(r"\b(?:attack\w*|(?:air)?strik\w*|struck|bomb\w*|raid\w*|shell(?:s|ed|ing)|missiles?|rockets?|drones?|projectiles?|launch\w*|(?<!blasts )(?<!explosions )hit|target\w*|jets"
                    r"|warplanes|operation|offensive|campaign|barrage|salvo|military action|retaliat\w*|responsib\w+|blam\w+|behind)\b", re.I)
ALSO_HEARD = re.compile(r"(?:,|\s(?:with|and|-|–))\s+(?:\S+\s+){0,3}(?:explo|blast).*$", re.I)     # "US, Israel strike Iran, explosions heard nationwide"
NOT_YET = re.compile(r"\b(?:fears?|threat\w*|warn\w*|weigh\w*|tensions?|ahead of|possible|looms?|expected)\b", re.I)


def only_heard(headline, text):
    """The headline says who struck, and the text only that something exploded."""
    claim = ALSO_HEARD.sub("", main_clause(headline))
    who = STRIKER.match(claim)
    if not who or not EXPLOSION.search(text) or EXPLOSION.search(claim) or STRUCK.search(text) and not NOT_YET.search(text):
        return False
    named = lambda words: {"iran" if name == "guards" else name for name in ideas(words)[2] | ideas(words)[0] & PARTIES}
    return bool(named(who[0])) and not named(who[0]) & named(main_clause(text))


def coverage(headline, text):
    """Share of the headline's own claim that a text also reports, 0 to 1. A country counts half."""
    return _share(ideas(main_clause(headline)), text)


def _share(claim, text):
    what, sites, countries = claim
    total = len(what) + len(sites) + .5 * len(countries)
    if not total:
        return 0.0
    said, places, lands = ideas(text)
    if said & {"attack", "blast"} and (EXPLOSION.search(text) or "blast" in what):
        said = said | {"attack", "blast"}       # one report's explosion is the next one's strike
    return (len(what & said) + len(sites & places) + .5 * len(countries & lands)) / total


REACTION = re.compile(r"\b(?:condemns?|condemned|condemnation|denounces?|denounced|deplores?|slams?|slammed|welcomes?|welcomed|hails?|praises?|congratulates?|"
                      r"offers? condolences|expresses? (?:solidarity|condolences|concern|support)|reaffirms? .{0,30}solidarity|stands? with)\b", re.I)
EARLIER = re.compile(r"\b(?:last (?:week|month|year)|(?:weeks|months|years) ago|since last)\b", re.I)
CARRIES = .55       # a report from another outlet carries the headline's claim from this share of it
TELLS = .5          # a text this close to the headline tells the same thing in other words
BORROWED = .35      # text from another report must itself name this share of the claim, whatever its headline says
SAYS = re.compile(r"\b(?:says?|said|confirms?|announces?|reports?)\b", re.I)


def reacts(title):
    """A statement about an event, such as a condemnation, is not a report of it."""
    main = main_clause(title)
    match = REACTION.search(main)
    # "Kuwait says drones came from Iraq, condemns escalation" reports something first.
    return bool(match) and not SAYS.search(main[:match.start()])


def other_toll(headline, text):
    """Both give a number of dead, hurt or missing and no number agrees. "More than 40" and 43 agree; 4 and 1,830 do not."""
    stated, told = stated_counts(headline), stated_counts(text)
    shared = stated.keys() & told.keys()
    near = lambda a, b: a == b or min(a, b) > 5 and .6 * a <= b <= 1.7 * a
    return bool(shared) and not any(near(stated[unit], told[unit]) for unit in shared)


RISING = re.compile(r"\btoll\b.{0,40}\b(?:rises?|rose|climbs?|jumps?|soars?|surges?|tops|passes|reaches|hits|exceeds)\b", re.I)


# A total for a period counts many attacks: "since August", "over past week", "since dawn". Its number is never this event's toll.
_N = r"(?:(?:less than |under |just |the )?(?:\d+|two|three|four|five|six|seven|eight|nine|ten|twelve))"
PERIOD = rf"(?:this (?:year|month|week)|(?:past|last) (?:[\w-]+ )?(?:days|weeks?|months?|years?)|(?:over|in|within) (?:a|less than a|{_N}) (?:weeks?|months?|years?)|in 20\d\d)\b"
A_DAY = r"(?:since (?:dawn|midnight|(?:this |early )?morning|last night)|(?:past|last) (?:day\b(?! (?:of|in|on|at)\b)|24 hours))\b"
DAY_TOTAL = re.compile(rf"\b{A_DAY}", re.I)
TOTAL = re.compile(rf"\bsince\b|\b{PERIOD}|\b{A_DAY}", re.I)
# Some of them still say that this event killed: a day's total, "40 killed in deadliest attack since truce", "three killed ahead of
# talks this week". The words must name one attack or meeting and hold no count, unlike "largest hospital says 214 killed since August".
_PLAIN = r"(?:(?!\b(?:kill|dead|die|toll|wound|injur|say|said)|\d)[^,;:])"
ONE_EVENT = re.compile(rf"\b{A_DAY}|\b(?:deadliest|bloodiest|worst|biggest|largest|heaviest|first|second|third|fourth|fifth) {_PLAIN}{{0,30}}?"
                       rf"\b(?:attack|strike|airstrike|raid|bombing|blast|explosion|shooting|assault|massacre)\b{_PLAIN}{{0,40}}?\b(?:since\b|{PERIOD})"
                       rf"|\b(?:ahead of|before) {_PLAIN}{{0,30}}?\b(?:talks?|visit|summit|meeting|vote|elections?|trip) this (?:week|month|year)\b", re.I)


def running(title):
    """Whether a total for a period is all the headline gives, so that it tells nothing of this event."""
    return bool(TOTAL.search(ONE_EVENT.sub(" ", title)))


def toll_grew(headline, title):
    """"Death toll rises to 40" confirms a headline that says 20 died. A plain "40 killed" can be another strike, and a toll a
    hundred times higher counts a war."""
    stated, told = stated_counts(headline), stated_counts(title)
    return bool(RISING.search(title)) and not TOTAL.search(title) and 0 < stated.get("deaths", 0) <= told.get("deaths", 0) < 100 * stated.get("deaths", 0)


def elsewhere(headline, text):
    """Both name a city, port or province, and none agrees: Riyadh is not Taiz, whoever attacked them."""
    ours, theirs = ideas(main_clause(headline))[1], ideas(text)[1]
    return bool(ours and theirs) and ours.isdisjoint(theirs)


def other_country(headline, text):
    """The text names places, all of them outside the countries the headline names: a live page's Gaza paragraph under Iraq."""
    (_, ours, home), (_, sites, lands) = ideas(headline), ideas(text)
    if not home or ours or not sites or home & lands:
        return False
    return not any(site in WHERE.get(land, "").split() for land in home for site in sites)


def only_stopped(headline, text):
    """The headline reports a strike and the text only an interception: the coalition striking Houthis is not the coalition
    downing a Houthi drone."""
    ours, theirs = ideas(main_clause(headline))[0], ideas(text)[0]
    return "attack" in ours and "stopped" not in ours and "stopped" in theirs and not theirs & {"attack", "blast", "killed", "wounded"}


# A change of count can be a milestone in the same story. It cannot establish
# the earlier figure. Count vessels explicitly, not crew, weapons or dates.
SHIP_NUMBER = re.compile(
    r"(?<![\w.,-])(\d{1,2}|" + "|".join(NUMBER_WORDS) + r")\s+"
    r"(?:(?:['‘’\"“]?violating['’\"”]?|oil|crude|cargo|commercial|merchant|container|foreign)\s+){0,3}"
    r"(?:tankers?|ships?|vessels?|freighters?)\b(?! (?:crews?|sailors?|seafarers?|workers?|owners?|captains?)\b)", re.I)
APPROXIMATE = re.compile(r"\b(?:at least|up to|more than|over|nearly|about|around|another|additional|"
                         r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety) $", re.I)
INTERCEPT = re.compile(r"\b(?:intercept\w*|downs|downed|shot down|shoots? down)\b", re.I)


@lru_cache(maxsize=8192)
def affected_ships(text):
    if not ideas(text)[0].intersection({"attack", "mine", "blast", "damaged", "seize"}):
        return frozenset()
    return frozenset(int(m[1]) if m[1].isdigit() else NUMBER_WORDS[m[1].lower()]
                     for m in SHIP_NUMBER.finditer(text) if not APPROXIMATE.search(text[:m.start()]))


def incompatible_claims(headline, text):
    """Veto corroboration and summary reuse without splitting a continuing story."""
    ours, theirs = ideas(headline)[0], ideas(text)[0]
    if "vessel" in ours and "vessel" in theirs:
        a, b = affected_ships(headline), affected_ships(text)
        if a and b and a.isdisjoint(b):
            return True
    # A report of the coalition striking Yemen or Houthis attacking a
    # substation cannot substantiate an interception. Preserve reports about
    # the casualties caused by debris from the intercepted missile.
    for action, other, wording in ((ours, theirs, headline), (theirs, ours, text)):
        if ("stopped" in action and action & {"drone", "missile"} and INTERCEPT.search(wording)
                and not action & {"attack", "killed", "wounded", "damaged", "blast"}
                and "attack" in other and "stopped" not in other):
            return True
    return False


FIRST_SENTENCE = re.compile(r"[^.!?]*")


SPOKEN = re.compile(r"[A-Z][^:]{2,40}:\s")      # "GCC Sec-Gen: Continued Houthi Attacks Are Criminal" is itself a statement


# A shared actor is weak evidence when reports name different targets. Restrict this
# veto to explicit targets, so "embassy says a base was hit" is not a second incident.
FACILITY = re.compile(r"\b(?P<diplomatic>embass(?:y|ies)|consulates?)\b|\b(?:air\s*bases?|(?:military|army|naval|air|american|us|u\.s\.?) bases?)\b", re.I)
TARGET_ACTION = re.compile(r"\b(?:attack|strike|hit|target|bomb|shell|threaten|raid|damage|struck|fire|blast|threat)\w*\b", re.I)
SPEAKER = re.compile(r"\s+(?:says?|said|reports?|confirms?|denies|warns?|condemns?|announces?)\b", re.I)


@lru_cache(maxsize=8192)
def target_types(title):
    if not TARGET_ACTION.search(title):
        return frozenset()
    return frozenset("diplomatic" if m["diplomatic"] else "military"
                     for m in FACILITY.finditer(title) if not SPEAKER.match(title, m.end()))


@lru_cache(maxsize=8192)
def condemned_places(title):
    # Ignore the speaker and alleged attacker. The common prefix "UAE
    # condemns terrorist attack" cannot reconcile different attack sites.
    match = re.search(r"\b(?:condemn\w*|denounc\w*|deplor\w*)\b.*?\b(?:attacks?|strikes?|targeting|bombings?)\b", title, re.I)
    if not match:
        return frozenset()
    target = title[match.end():]
    _, sites, countries = ideas(target)
    places = {code for code, cities in WHERE.items() if sites.intersection(cities.split())}
    if re.search(r"\bChad\b", target, re.I):
        places.add("chad")
    return frozenset(places or countries)


@lru_cache(maxsize=8192)
def period_toll(title):
    # Context after "since" can name an officeholder or attack without
    # identifying the incident responsible for this cumulative death toll.
    before, _, _ = title.lower().partition(" since ")
    return (before != title.lower() and running(title)
            and bool(re.search(r"\b(?:killed|dead|deaths|death toll)\b", before))
            and bool(re.search(r"\b\d+\b", before))
            and not TARGET_ACTION.search(before))


def different_targets(left, right):
    if site_conflict(left, right) or outcome_conflict(left, right):
        return True
    places = condemned_places(left)
    if places and (other := condemned_places(right)) and places.isdisjoint(other):
        return True
    a, b = target_types(left), target_types(right)
    return bool(a and b and a.isdisjoint(b))


def tells(headline, text, report_title=""):
    """Whether a publisher's text can stand under this headline as its summary: "yes", "background" or "".

    "background" is the publisher's own text for this very report that adds context without restating the claim. Text from
    another report must carry the claim, in its headline or its words. No text may give another toll, another place, or only an older event."""
    if not text:
        return ""
    if not headline:   # nothing to disagree with
        return "yes"
    own = " ".join(str(report_title or "").casefold().split()) in {"", " ".join(str(headline).casefold().split())}
    share = coverage(headline, text)
    # The UKMTO incident heading stays fixed when the issuer amends its own notice.
    amendment = own and re.match(r"^UKMTO #\d+\b", headline) and re.match(r"^UPDATE \d+:", text)
    if (not amendment and contradicts(headline, text)) or (not own and contradicts(headline, report_title)):
        return ""
    if unverified(headline) != unverified(text) or (not own and unverified(report_title) != unverified(headline)):
        return ""
    if incompatible_claims(headline, text) or different_targets(headline, text) or other_toll(headline, text) or elsewhere(headline, text) or share < .6 and EARLIER.search(text) \
            or other_country(headline, text) or reacts(FIRST_SENTENCE.match(text)[0]) and not (reacts(headline) or own and SPOKEN.match(headline)):
        return ""
    if leader_conflict(report_title, text) or leader_outcome_mismatch(headline, text) or leader_outcome_mismatch(headline, report_title):
        return ""
    if own:
        return "yes" if share >= TELLS else "background"
    if site_conflict(report_title, text) or site_conflict(headline, report_title):
        return ""
    if outcome_conflict(headline, report_title) or incompatible_claims(headline, report_title):
        return ""
    if reacts(report_title) and not reacts(headline) or other_toll(headline, report_title) or only_stopped(headline, text):
        return ""
    if share < BORROWED or max(share, coverage(headline, report_title)) < CARRIES:
        return ""
    return "yes" if share >= TELLS else "background"


# "Hit by strikes, not mines" and "US says Iran is lying about mines" say the opposite of "tankers hit mines" in the same words. A vow
# ("will not go unanswered", "will not surrender") denies nothing.
NEGATED = re.compile(r"\b(?:den(?:y|ies|ied)|refutes?|refuted|disputes?|(?<!cause )disputed|debunk\w*|lying|lies about|false(?:ly)?|baseless|fabricat\w+|untrue|"
                     r"(?:did|does|do|is|was|were|are|has|have|had)n['’]?t|never|(?<!will )(?<!would )(?<!to )not(?! (?:only|just|immediately|yet|clear|known|hurt|injured|harmed|wounded))|"
                     r"little basis in fact|no ['’‘\"“]?(?:[\w-]+['’\"”]? ){0,3}(?:evidence|plans?|proof|sign|intention)|lacks? (?:\w+ )?evidence|reject(?:s|ed)?|refuse[sd]?|rul(?:es?|ed) out)\b", re.I)
_MONEY = r"\b(?:oil|crude|brent|gold|stocks?|shares|prices?|rial|lira|bourse|index)\b"
OPPOSITES = [(re.compile(a, re.I), re.compile(b, re.I)) for a, b in (
    (_MONEY + r".*\b(?:rises?|rose|jump(?:s|ed)?|surge[sd]?|climb(?:s|ed)?|gain(?:s|ed)?|soar(?:s|ed)?|tops?|up)\b",
     _MONEY + r".*\b(?:falls?|fell|drop(?:s|ped)?|slid(?:es?)?|slip(?:s|ped)?|tumble[sd]?|plunge[sd]?|eases?|sinks?|retreat(?:s|ed)?|lower|down)\b"),
    (r"\b(?:reopen\w*|resum(?:es?|ed|ing)|restor(?:es?|ed)|continues? (?:\w+ ){0,2}despite)\b", r"\b(?:close[sd]?|closure|shut\w*|halt(?:s|ed)?|suspend(?:s|ed)?|grinds? to a halt)\b"),
    (r"\b(?:accept(?:s|ed)?|agree[sd]?|approve[sd]?)\b", r"\b(?:reject(?:s|ed)?|refuse[sd]?|veto(?:es|ed)?|collapse[sd]?)\b"))]


# Any wording that also says no: "says it will not disarm" agrees with "refuses to disarm".
SAYS_NO = re.compile(NEGATED.pattern + r"|\b(?:not|won['’]?t|can['’]?t|(?:no|without)(?! (?:\w+ )?(?:casualt|injur|damage|warning|death|one ))|ruling out|turn(?:s|ed)? down)\b", re.I)
CLAUSE_END = re.compile(r"[,;:]|\b(?:after|as|amid|while|despite|says?|said)\b", re.I)
ACTORS = frozenset({"hezbollah", "houthi", "hamas", "irgc", "kataib", "kataeb", "trump", "eisenkot", "netanyahu"})     # sharing only a name is not sharing an event


def denied(text):
    """What a headline says did not happen: the words the denial governs, or all of it for "claims are baseless"."""
    m = NEGATED.search(text)
    if not m or re.search(r"\bif\b", text[:m.start()], re.I):
        return frozenset()
    what = ideas(CLAUSE_END.split(text[m.end():].lstrip(" ,"), maxsplit=1)[0])[0] - ACTORS
    return what or (ideas(text)[0] - ACTORS if re.search(r"fals|baseless|fabricat|untrue|disput|debunk|lying|n['’]?t$", m[0], re.I) else what)


# Silence or inability to verify is different from denying an event.
# Mirror these narrow summary guards in wire-clusters.js.
UNVERIFIED = re.compile(
    r"\b(?:(?:cannot|can not|could not|did not|unable to|(?:can|could|did)n['’]t) "
    r"(?:immediately |independently )?(?:confirm|verify)|"
    r"(?:cannot|could not|couldn['’]t) be (?:independently )?(?:confirmed|verified))\b", re.I)
NO_CASUALTIES = re.compile(r"\b(?:no casualties|no (?:one|people) (?:was |were )?(?:killed or injured|hurt))\b", re.I)
CASUALTIES = re.compile(r"\b(?:kills?|killed|dead|wounded|injured|injures?|fatalities)\b", re.I)
MISSED = re.compile(r"\b(?:(?:failed|unable) to (?:intercept|shoot down)|(?:was|were) not (?:intercepted|shot down))\b", re.I)


def unverified(text):
    return bool(UNVERIFIED.search(text or ""))


def opposite_outcome(left, right):
    for no, yes in ((left, right), (right, left)):
        if (NO_CASUALTIES.search(no) and CASUALTIES.search(yes)
                and not (NO_CASUALTIES.search(yes) or SAYS_NO.search(yes))):
            return True
        if (MISSED.search(no) and INTERCEPT.search(yes) and not MISSED.search(yes)
                and not NEGATED.search(no) and not SAYS_NO.search(yes)
                and ideas(no)[0] & ideas(yes)[0] & {"drone", "missile"}):
            return True
    return False


def contradicts(headline, text):
    """One says something happened and the other that it did not, or that the opposite did. A report that is silent on what the
    other denies does not contradict it."""
    cut = lambda t: SECOND_CLAUSE.sub("", OPENING.sub("", str(t)))
    ours, theirs = cut(headline), cut(text)
    if unverified(ours) or unverified(theirs):
        return False
    if opposite_outcome(ours, theirs):
        return True
    denies = [bool(NEGATED.search(t)) for t in (ours, theirs)]
    # "Trump: no immediate plan on Iran" and "Oil falls after Trump rules out strikes" agree, wherever the denial stands.
    if denies[0] != denies[1] and not SAYS_NO.search(text if denies[0] else headline):
        no, yes = (ours, text) if denies[0] else (theirs, headline)
        if denied(no) & ideas(yes)[0]:
            return True
    return any(a.search(x) and b.search(y) and not a.search(y) and not b.search(x)
               for a, b in OPPOSITES for x, y in ((ours, theirs), (theirs, ours)))


ORDINAL = re.compile(r"\b(?:(second|2nd)|(third|3rd)|(fourth|4th)|(fifth|5th))\b(?! (?:day|week|month|year|time)\b)", re.I)
AFTERMATH = re.compile(r"\b(?:after|following)\s+(?:\S+\s+){2,}\S.*$", re.I)
LOOKING_AHEAD = re.compile(r"\s+(?:ahead of|before|amid)\s+(?:\S+\s*){1,6}$", re.I)     # "Strikes kill six in Gaza ahead of Eisenkot-Trump talks" is not about the talks
SAME, INSIDE, WHOLE = .4, .6, .6     # shares of the claim that make another report in the same story a report of it; measured on labelled pairs


def role(lead, title):
    """What a report in the story does with the lead's claim: "carries" it, "reacts" to it, or tells something "related".

    Only a report that carries the claim can corroborate it. The story already groups like reports, so a paraphrase needs a
    smaller share here than a borrowed summary does. A denial, another place, another toll, another numbered attack
    and another government's statement are never the same claim."""
    lead, title = " ".join(str(lead or "").split()), " ".join(str(title or "").split())
    if lead.casefold() == title.casefold():
        return "carries"
    statement = reacts(lead)
    if reacts(title):
        if not statement:
            return "reacts"
        ours, theirs = statement_speaker(lead), statement_speaker(title)
        if ours and theirs and not ours & theirs:
            return "reacts"
    if leader_outcome_mismatch(lead, title) or unverified(lead) != unverified(title):
        return "related"
    if incompatible_claims(lead, title) or different_targets(lead, title) or contradicts(lead, title):
        return "related"
    # "2 killed after largest rally yet": reports of the rally from before anyone died do not carry it.
    if AFTERMATH.search(lead) and stated_counts(short := SECOND_CLAUSE.sub("", lead)) and len(short.split()) < 4 and not ideas(title)[0] & {"killed", "wounded", "missing"}:
        return "related"
    if not any(ideas(main_clause(lead))) or not any(ideas(title)):
        return "carries"      # nothing readable to compare, such as an Arabic headline: keep the grouping's judgement
    title = LOOKING_AHEAD.sub("", title)
    share = coverage(lead, title)
    # "Nakilat assesses damage after an LNG tanker was hit": a report that Nakilat's tanker was hit tells this story too. A report of
    # tanker attacks does not tell that "Iraq sends a delegation after tanker attacks": it has none of the headline's first half.
    if AFTERMATH.search(lead) and ideas(main_clause(lead))[0] & ideas(title)[0] and _share(ideas(OPENING.sub("", lead)), title) >= WHOLE:
        share = max(share, SAME)
    if elsewhere(lead, title) or only_stopped(lead, title) or only_heard(lead, title):
        return "related"
    # A toll grows, so a detailed headline matched almost in full keeps its claim. "Strike kills two in Gaza" has no such detail.
    what, sites, _ = ideas(main_clause(lead))
    if other_toll(lead, title) and not toll_grew(lead, title) and not (share >= .8 and len(what) + len(sites) >= 5):
        return "related"
    counts = [{i for m in ORDINAL.finditer(text) for i, hit in enumerate(m.groups()) if hit} for text in (lead, title)]
    if all(counts) and not counts[0] & counts[1]:
        return "related"
    # A short headline ("Iraq Deploys Forces Across Baghdad") can sit wholly inside a longer lead.
    return "carries" if share >= SAME or share >= .3 and coverage(title, main_clause(lead)) >= INSIDE else "related"
