"""What moved a story on, and when.

``developments(members)`` reads a story's headlines in time order and returns the ones that add a step the earlier headlines did
not have: a first toll or a higher one, another attack, a claim or a denial, a delegation sent and its arrival, talks, a deal,
an alert, a closure and a reopening. A repeat, a paraphrase, a condemnation, a round-up, analysis or the same news from a
second newsroom adds nothing. The reader's Key events, the twelve-hour rule for the top story and the ranking all use it.

The rules read headlines. They do not judge whether a step happened, only that a publisher reported it; the reader shows that
publisher's own headline beside it.
"""
import re
from functools import lru_cache

import claims
from digest_quality import digest_eligible
from news_index import NUMBER_WORDS, stated_counts

_NUM = r"(\d[\d,]*|" + "|".join(w for w in NUMBER_WORDS if w != "zero") + r")"
SHIPS = r"(?:tankers?|vessels?|ships?|carriers?|freighters?)"
WEAPONS = r"(?:drones?|missiles?|rockets?|uavs?|projectiles?)"
SENT = r"(?:delegations?|envoys?|emissar(?:y|ies)|(?:prime |foreign )?ministers?|politicians?|officials?|negotiators?|mediators?|team|[A-Z][\w-]+ [A-Z][\w-]+)"
# (kind, what the reader sees, the wording). One step is reported once per story, whichever outlet has it first.
STEPS = tuple((kind, label, re.compile(rule, re.I)) for kind, label, rule in (
    ("claimed", "Claim of responsibility", r"\bclaims? (?!(?:he|she|that)\b)(?:responsib\w+|(?:\w+ ){0,3}(?:attacks?|strikes?|hits?))|\bclaimed responsib\w+|\badmits? (?:\w+ ){0,3}(?:attack|strike)\w*"
     r"|\b(?:say|says|said) (?:it|they|its \w+|their \w+) (?:has |have |had )?(?:struck|hit|attacked|targeted|fired|launched|carried out)\b"),
    ("charged", "Charges", r"\b(?:indicts?|indicted|charged with|accused of (?:murder|treason|spying|espionage|corruption))\b"),
    ("blamed", "Blame assigned", r"\b(?:blames?|blamed|accuses?|accused(?! of (?:murder|treason|spying|espionage|corruption))|holds? .{3,30} responsible)\b|\blaunched from\b|\b(?:behind|responsible for) (?:the |\w+ )?(?:attacks?|strikes?)\b|\bnot (?:traced|launched) (?:to|from)\b"),
    ("denied", "Denial", r"\b(?:den(?:y|ies|ied)|refutes?|retract\w*|debunk\w*|baseless)\b"),
    ("disputed", "Account disputed", r"\bnot (?:naval |sea )?mines\b|\black(?:s|ing)? evidence\b|\b(?:contradicts?|disputes?|disputed|challenges?|challenged|casts? doubt)\b"),
    ("answered", "Response", r"\b(?:retaliat(?:es|ed)|strikes? back|hits? back|launch(?:es|ed) (?:retaliatory|counter)\w*|responds? with)\b"),
    ("threat", "Warning or threat", r"\b(?:threatens?|threatened|(?<!experts )(?<!analysts )(?<!agencies )(?:warns?|warned)|vows?|vowed|ultimatum)\b|\bwill (?:meet|face|draw) (?:\w+ ){0,3}respon[sd]e?\b|\btells? .{3,45} (?:to|not to) (?:stay|leave|keep|stop|halt|withdraw|evacuate|move)\b"),
    ("sent", "Envoys sent", r"\b(?:sends?|to send|sending|dispatch(?:es|ed)?|orders?|will send)\b.{0,45}\b" + r"(?:delegations?|envoys?|emissar(?:y|ies)|politicians?|negotiators?|mediators?|ministers?)\b|\bto send [A-Z]\w+(?:[ -][A-Z]\w+)+ to\b"),
    ("arrived", "Arrival", r"\b(?:arrives?|arrived|lands?|landed|touch(?:es|ed) down)\b(?! (?:in|as) time)|\breceives? (?:the )?(?:bod(?:y|ies)|remains)\b|\bdelegation (?:is )?in [A-Z]\w+"),
    ("met", "Talks held", r"\b(?:meets|met|(?<!to )(?<!set )meet|(?<!to )holds? (?:\w+ )?(?:talks|meeting)|begins? talks|(?<!for )(?<!ahead of )talks with|talks (?:begin|began|start|started|resume|resumed|open|opened))\b(?! (?:demand|target|need)s?)"),
    ("agreed", "Agreement", r"\b(?:agrees?|agreed)\b (?:to|on|with)\b|\b(?:reach(?:es|ed)?|signs?|signed|seals?|strikes?|struck|clinch\w*|finali[sz]\w*) (?:\w+ ){0,4}(?:deals?|agreements?|accords?|pacts?|treat(?:y|ies)|memorandum)\b"),
    ("truce", "Truce or pause", r"\b(?:announces?|declares?|agrees?|begins?|enters?|accepts?|extends?)\b.{0,30}\b(?:ceasefire|truce|pause)\b|\b(?:pauses?|suspends?|freez(?:es|ing)|calls? off) (?:\w+ ){0,3}(?:protests?|attacks?|strikes?|operations?)\b"),
    ("rejected", "Rejection", r"\b(?:rejects?|rejected|refuses?|refused|turns? down|walks? out|collaps(?:es|ed)|breaks? down|broke down)\b"),
    ("ruled-out", "Plan ruled out", r"\brul(?:es|ed) out\b|\bno (?:immediate |current )?plans?\b"),
    ("alert", "Forces moved or on alert", r"\b(?:highest level|high alert|combat readiness|on alert|state of emergency|mobili[sz]\w+)\b|\b(?:deploys?|redeploys?|(?:has|have|had|are|were|is|was) (?:been )?deployed)\b|\btighten\w* security\b|\breinforce(?:s|d|ments)\b"),
    ("closed", "Closure or halt", r"\b(?:clos(?:es|ed)|closure|shuts?|shut down|shutdown|halts?|halted|suspend(?:s|ed) (?:\w+ ){0,3}(?:exports?|flights?|operations?|shipping|traffic|transit|production)|grinds? to a halt)\b|\bblocks? (?:\w+ ){0,3}(?:roads?|port|strait|border|airport)\b|\bevacuat(?:es|ed|ing)\b"),
    ("continues", "Continues despite it", r"\bcontinues? (?:\w+ ){0,2}(?:despite|after)\b"),
    ("reopened", "Reopening", r"\b(?:reopen\w*|resum(?:es|ed) (?!talks)\w+|restor(?:es|ed))\b"),
    ("sanctions", "Sanctions", r"\b(?:sanctions?|sanctioned|blacklists?|(?<!-)designat(?:es|ed))\b (?!relief|waiver)(?=\w)"),
    ("decided", "Decision or vote", r"\b(?:approves?|approved|passes|passed|votes? (?:to|for|against|in)|voted|ratif(?:y|ies|ied)|sworn in|elects?|elected|appoints?|appointed|names? new)\b"),
    ("resigned", "Resignation or removal", r"\b(?:resigns?|resigned|resignation|steps? down|sacks?|sacked|dismiss(?:es|ed) (?:\w+ )?(?:minister|chief|commander|head)|ousted)\b"),
    ("arrested", "Arrests or seizure", r"\b(?:arrests?|arrested|detains?|detained|seiz(?:es|ed)|captur(?:es|ed))\b"),
    ("freed", "Release or rescue", r"\b(?:frees|freed|releases? (?:\w+ ){0,2}(?:hostages?|prisoners?|detainees?|crew|sailors?)|rescue[sd]?|evacuated safely)\b"),
    ("withdrew", "Withdrawal", r"\b(?:withdraws?|withdrew|pulls? out|pulled out)\b"),
    ("clashes", "Clashes", r"\bclash(?:es|ed|ing)?\b|\b(?:battles?|battling|fighting)\b|\bgunfire\b"),
    ("inquiry", "Investigation", r"\b(?:launch(?:es|ed)|opens?|opened|orders?|ordered|forms?|formed)\b.{0,25}\b(?:probe|investigation|inquiry|committees?)\b|\b(?:probe|investigation|inquiry) (?:finds?|found|concludes?|concluded)\b"),
    ("figure-killed", "Senior figure killed", r"\b(?:kill(?:s|ed)?|assassinat(?:es|ed)|slain)\b(?:(?!\bas\b|\bafter\b).){0,70}\b(?:commanders?|chiefs?|leaders?|generals?|scientists?)\b|\b(?:commanders?|chiefs?|leaders?|generals?|scientists?)\b(?:(?!\bsays?\b|\bsaid\b|\bafter\b|\bas\b).){0,60}\b(?:killed|assassinated|slain)\b"),
    ("deaths", "Deaths reported", r"\b(?:kills?|killed|dead|dies|died|slain|assassinat(?:es|ed))\b"),
    ("missing", "People missing", r"\bmissing\b"),
    ("sunk", "Ship lost", r"\b(?:sinks|sank|sunk|capsiz\w*)\b"),
    ("market", "Market reaction", r"\b(?:oil|crude|brent|gold|stocks?|shares|gas)\b(?: prices?)? (?:falls?|fell|drops?|dropped|slides?|slid|jumps?|jumped|surges?|surged|rises?|rose|tumbles?|plunges?|soars?|gains?|climbs?)\b|\bbrent tops\b"),
))
AGAIN = re.compile(r"\b(second|third|fourth|fifth|sixth|another|fresh|new|renewed|(?:two|three|four|\d+) more)\s+(?:[\w'’-]+\s+){0,2}(?:attacks?|strikes?|airstrikes?|waves?|barrages?|raids?|" + SHIPS + "|" + WEAPONS + r")\b", re.I)
SHIP_COUNT = re.compile(r"(?<![\w$€£.,])" + _NUM + r"\s+(?:more\s+)?(?:(?!as\b|and\b|after\b|in\b|on\b|off\b|by\b|of\b|for\b|to\b|when\b|killed\b|dead\b)[\w'’-]+\s+){0,2}?" + SHIPS + r"\b", re.I)
A_SHIP = re.compile(r"\b" + SHIPS + r"\b", re.I)
HIT = re.compile(r"\b(?:hit|struck|strikes?|attack\w*|target\w*|ablaze|fire|explod\w*|mines?|seized|sinks?|sank)\b", re.I)
SKIP = re.compile(r"^[^:]{3,40}\b(?:latest|live)\s*:|\b(?:latest|live) updates\b|^(?:middle east|iran|gulf|yemen)(?: \w+)? (?:war|crisis|conflict)\b[^:]*:|\bkey takeaways\b|\bwhat to know\b|\bat a glance\b"
                  r"|^(?:opinion|analysis|explainer|why|how|what|will|can|should|is|are)\b|\?\s*$|;|^(?:[^,]{12,}, ){2,}[^,]{12,}$", re.I)
# Reported as a possibility, not a step: "Macron expected to visit", "Iran could close Hormuz".
NOT = re.compile(r"\b(?:(?:did|does|do|is|was|were|are|has|have|had|wo|ca)n['’]?t|not|never|without)\b(?:\s+[\w'’-]+){0,3}\s*$", re.I)     # what stands before a step that did not happen
MAYBE = re.compile(r"\b(?:could|may|might|would|if|expected to|set to|seeks? to|urges?|calls? (?:for|on)|wants?|considers?|mulls?|ahead of|fears? of)\b", re.I)
# What a story already knows from a headline that says it in passing: that people died, and who struck.
DEADLY = re.compile(r"\b(?:kill\w*|dead(?:ly)?|deaths?|died|slain|fatal\w*)\b", re.I)
ATTACKER = re.compile(r"\b(?:israeli?|idf|us|u\.s\.|american|saudi(?:-led)?|iran(?:ian)?|irgc|houthis?|hezbollah|hamas|turkish|russian|syrian|iraqi)(?: coalition)?(?: [\w-]+)?"
                      r" (?:strikes?|airstrikes?|attacks?|raids?|fire|shelling|bombing|missiles?|drones?)\b", re.I)
BACKGROUND_TOLL = re.compile(r"\b(?:that|which|who) (?:ha[sd] |have |also )?(?:kill|wound|injur)\w*", re.I)
VIOLENT = {"toll", "another", "ships", "deaths", "figure-killed", "missing", "number-change"}
UNIT_LABEL = {"deaths": "Deaths", "injured": "Injured", "missing": "Missing", "casualties": "Casualties"}
DATE = re.compile(r"\b\d{1,2}(?:st|nd|rd|th)?[ -](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w* \d{1,2}\b|\bday \d+", re.I)
PEOPLE = (("deaths", r"killed|dead|die[sd]?|dying|deaths?|slain|martyred"), ("injured", r"wounded|injured|hurt|injuries"), ("missing", r"missing"))
FIGURE = re.compile(r"(?<![\w.])" + _NUM + r"(?![\w.]*\d)((?:[ -][a-z'’-]+){1,4})", re.I)
VERB_FIGURE = re.compile(r"\b(kill|injur|wound)\w*\s+(?:at least |more than |nearly |about |around )?" + _NUM + r"\b", re.I)
TOLL_FIGURE = re.compile(r"\btoll\b\D{0,60}?(\d[\d,]*)", re.I)


def _value(word):
    return int(word.replace(",", "")) if word[0].isdigit() else NUMBER_WORDS[word.lower()]


def figures(title):
    """The people a headline counts: {"deaths": 5, "injured": 12}. A date or a day number is not a figure."""
    plain, found = DATE.sub(" ", title), {}
    def add(unit, n):
        found[unit] = max(n, found.get(unit, 0))
    for unit, n in stated_counts(plain).items():
        add(unit, n)
    for verb, n in VERB_FIGURE.findall(plain):
        add("deaths" if verb.lower() == "kill" else "injured", _value(n))
    for n in TOLL_FIGURE.findall(plain):
        add("deaths", _value(n))
    for n, after in FIGURE.findall(plain):
        for word in re.split(r"[ -]", after)[1:]:     # the first thing counted after the figure
            unit = next((name for name, words in PEOPLE if re.fullmatch(words, word, re.I)), None)
            if unit:
                add(unit, _value(n))
                break
    return found


def _ships(title):
    if not HIT.search(title):
        return 0
    counts = [n for n in map(_value, SHIP_COUNT.findall(title)) if n < 100]
    return max(counts, default=1 if A_SHIP.search(title) else 0)


@lru_cache(maxsize=8192)
def steps(title):
    """The steps a headline reports, as {kind: label}. A step in a "could" or "calls for" clause is not one."""
    maybe = MAYBE.search(title)
    text = title[:maybe.start()] if maybe else title
    found = {}
    for kind, label, rule in STEPS:
        if (m := rule.search(text)) and (kind in {"denied", "disputed", "ruled-out", "blamed"} or not NOT.search(text[:m.start()])):
            found[kind] = label
    return found


def bundles(title):
    """Two events in one headline: "Israeli strikes kill 4 in Gaza, Houthis target Saudi power stations"."""
    parts = re.split(r",\s+(?:as |while )?", title)
    if len(parts) != 2 or any(len(part.split()) < 4 for part in parts) or SPEAKER_TAIL.match(parts[1]):
        return False
    if claims.ideas(parts[0].split()[-1])[2] and claims.ideas(parts[1].split()[0])[2]:      # "blames US, Israel for strike" is a list
        return False
    a, b = map(claims.ideas, parts)
    return bool(a[2] and b[2] and a[0] and b[0]) and not a[2] & b[2]


SPEAKER_TAIL = re.compile(r"(?:[\w.'’-]+ ){1,4}(?:says?|said|reports?|warns?|confirms?|announces?)\b", re.I)


def skipped(row):
    title = row.get("title") or ""
    return bool(SKIP.search(title)) or bundles(title) or row.get("label") in {"analysis"} or not digest_eligible(row) or claims.reacts(title)


STRIKERS = {"israel", "us"}
# A step that shows an earlier one has happened: a report of the arrival that comes in after the talks were held is late, not new.
IMPLIES = {"arrived": {"sent"}, "met": {"sent", "arrived"}, "agreed": {"sent", "arrived", "met"}, "ruled-out": {"denied"}, "denied": {"ruled-out"}}


def another_front(headline, title):
    """The same side struck somewhere else: Israel in Gaza is not Israel in Lebanon."""
    if not (DEADLY.search(title) or HIT.search(title)) or not (DEADLY.search(headline) or HIT.search(headline)):
        return False
    ours, theirs = claims.ideas(headline)[2], claims.ideas(title)[2]
    return bool(ours & theirs & STRIKERS and ours - theirs - STRIKERS and theirs - ours - STRIKERS)


def developments(members, headline=""):
    """[(index, kind, label)] for the reports, in time order, that moved the story on. The first report of the event is "first"; a figure
    above every earlier one is a "number-change"; the rest are named after their step. With the story's headline, a report about
    another place (a Gaza strike grouped with one in Lebanon) is not a step in it."""
    out, known, tolls, ships, again, started = [], set(), {}, 0, set(), False
    topic = headline or (str(members[0].get("title") or "") if members else "")
    for i, row in enumerate(members):
        title = " ".join(str(row.get("title") or "").split())
        found, counts, hit = dict(steps(title)), figures(title), _ships(title)
        if counts.get("deaths", 0) >= 1000 and "deaths" not in tolls:
            found.pop("deaths", None)     # "10,000 killed by Israel" counts a war
        maybe = MAYBE.search(title)      # "No immediate plan for new strikes" is no new strike
        repeats = set() if {"threat", "ruled-out"} & found.keys() else {
            m[1].lower() for m in AGAIN.finditer(title[:maybe.start()] if maybe else title) if A_SHIP.search(topic) or not A_SHIP.search(m[0])}
        # A figure in the thousands counts a war or a year, not this event, unless it grew to that.
        rises = [unit for unit, n in counts.items() if n > tolls.get(unit, 0) and (n < 1000 or unit in tolls)]
        grown = next((unit for unit in rises if unit in tolls), None)
        away = bool(headline) and (claims.elsewhere(headline, title) or claims.other_country(headline, title) or another_front(headline, title))
        aside, new = away or skipped(row), None
        if started and not aside:
            if grown:
                new = ("number-change", f"{grown} {tolls[grown]} to {counts[grown]}")
            elif rises and rises[0] not in known and not BACKGROUND_TOLL.search(title):
                new = ("toll", f"{UNIT_LABEL.get(rises[0], rises[0].title())}: {counts[rises[0]]}")
            elif repeats - again:
                new = ("another", "Another attack")
            elif ships and hit > ships:
                new = ("ships", f"{hit} ships hit")
            else:
                fresh = [(kind, label) for kind, label in found.items() if kind not in known]
                new = fresh[0] if fresh else None
            # "Israeli strikes kill six in Gaza ahead of Eisenkot-Trump talks" is no step in the talks.
            if new and new[0] in VIOLENT and not (claims.ideas(claims.LOOKING_AHEAD.sub("", title))[0] & claims.ideas(topic)[0]) - claims.ACTORS:
                new = None
                aside = True
        elif started and grown and not away and claims.reacts(title) and counts[grown] <= 3 * tolls[grown]:
            new = ("number-change", f"{grown} {tolls[grown]} to {counts[grown]}")       # "Hamas slams Israel after strikes kill 14"
            tolls[grown] = counts[grown]
        if new:
            out.append((i, *new))
        if aside:
            continue       # a figure or a step first met in a condemnation or a round-up is credited to the report that states it
        if not started:
            topic += " " + title
            out.append((i, "first", "First report"))
        started = True     # the first report of this event, which a report from elsewhere can precede, is where the story starts
        known |= set(found).union(*(IMPLIES.get(kind, ()) for kind in found))
        known |= {"deaths"} if DEADLY.search(title) else set()
        known |= {"blamed"} if ATTACKER.search(title) else set()
        again |= repeats
        ships = max(ships, hit)
        for unit, n in counts.items():
            tolls[unit] = max(n, tolls.get(unit, 0))
            known.add(unit)
    return out or [(0, "first", "First report")]
