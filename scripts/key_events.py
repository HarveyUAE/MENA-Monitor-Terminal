"""What moved a story on, and when.

``developments(members)`` reads a story's headlines in time order and returns the ones that add a step the earlier headlines did
not have: a first toll or a higher one, another attack, a claim or a denial, a delegation sent and its arrival, talks, a deal,
an alert, a closure and a reopening. A repeat, a paraphrase, a condemnation, a round-up, analysis or the same news from a
second newsroom adds nothing. The reader's Key events, the twelve-hour rule for the top story and the ranking all use it.

The rules read headlines. They do not judge whether a step happened, only that a publisher reported it; the reader shows that
publisher's own headline beside it.
"""
import re
from datetime import datetime
from functools import lru_cache

import claims
from digest_quality import digest_eligible
from news_index import NUMBER_WORDS, casualty_figures, named_dead

INTERCEPT = r"\b(?:(?:forces|defen[cs]es) down|intercepts?|intercepted|intercepting|shoots? down|shot down|downs|downed|destroys?|destroyed) "
_NUM = r"(\d{1,3}(?:,\d{3})+|\d+|" + "|".join(w for w in NUMBER_WORDS if w != "zero") + r")"
SHIPS = r"(?:tankers?|vessels?|ships?|carriers?|freighters?)"
WEAPONS = r"(?:drones?|missiles?|rockets?|uavs?|projectiles?)"
PLACES = r"(?:power (?:stations?|plants?)|refiner(?:y|ies)|ports?|airports?|schools?|hospitals?|bases?|camps?)"
# A strike can jeopardize a truce without anyone issuing a threat.
AT_RISK = r"""(?!(?: (?:the|a|an))? ["'“‘]?(?:(?:fragile|shaky|tenuous|uneasy|delicate)["'”’]? )?(?:truce|cease[ -]?fire|peace talks|peace deal|stability)\b)"""
# "Struck an evacuated village" and "struck a village evacuated earlier"
# describe the target of the strike. Neither reports a fresh evacuation.
STRIKE_ACTION = r"(?<!-)\b(?:struck|hits?|bombed|shelled|targeted|attacked|strikes|(?:air)?strikes? on) "
TARGET_PLACE = r"(?:areas?|zones?|villages?|districts?|towns?|buildings?|neighbou?rhoods?)\b"
STRIKE_TARGET = re.compile(STRIKE_ACTION + r"(?:[\w’-]+ ){0,3}" + TARGET_PLACE + r" (?:already |previously )?$", re.I)
STRIKE_BEFORE = re.compile(STRIKE_ACTION + r"(?:(?:a|an|the) )?(?:(?:previously|already|recently) )?$", re.I)
TARGET_AFTER = re.compile(r" " + TARGET_PLACE, re.I)

# (kind, what the reader sees, the wording). One step is reported once per story, whichever outlet has it first.
STEPS = tuple((kind, label, re.compile(rule, re.I)) for kind, label, rule in (
    # "claims US base attack" names the target, unlike "claims US attacked".
    ("claimed", "Claim of responsibility", r"(?<!['’]s )(?<!\bover )(?<!\bprobe )(?<!\bafter )(?<!\bon )(?<!\bdespite )"
     r"\bclaims? (?:u\.?s\.?|american|israeli|saudi|iranian) (?:military |air |naval )?(?:base|embassy|consulate|airbase) "
     r"(?:attack|strike)s?(?: (?:in|near|outside) (?-i:[A-Z][\w-]*(?: [A-Z][\w-]*){0,2}))?[.!]?$"),
    # "Houthis claim attack on port", not "Knesset to probe claims of Iran strike" or "Iran claims US strike killed five".
    ("claimed", "Claim of responsibility", r"(?<!['’]s )(?<!\bover )(?<!\bprobe )(?<!\bafter )(?<!\bon )(?<!\bdespite )\bclaims? (?!(?:he|she|that|of|on|over|about|from|by|it|us|u\.s\.|american|israeli?|saudi|iranian|ukrainian|coalition)\b)"
     r"(?:responsib\w+|(?:\w+ ){0,3}(?:attacks?|strikes?|hits?)\b)|\bclaimed responsib\w+|\badmits? (?:\w+ ){0,3}(?:attack|strike)\w*"
     r"|\b(?:say|says|said) (?:it|they|its \w+|their \w+) (?:has |have |had )?(?:struck|hit|attacked|targeted|fired|launched|carried out)\b"),
    ("charged", "Charges", r"\b(?:indicts?|indicted|charged with|accused of (?:murder|treason|spying|espionage|corruption))\b"),
    ("blamed", "Blame assigned", r"\b(?:blames?|blamed|accuses?|accused(?! of (?!attacking|launching|striking|firing|killing|targeting|bombing|shelling|planting))|holds? .{3,30} responsible)\b|\blaunched from\b|\b(?:behind|responsible for) (?:the |\w+ )?(?:attacks?|strikes?)\b"),
    ("legal", "Legal action", r"\b(?:begins?|starts?|takes?|launch(?:es|ed)|files?|filed) (?:\w+ ){0,2}(?:legal action|charges|lawsuit|case)\b|\bcharges (?:\d+|\w+ people|former|ex)\b|\barrest warrants? issued\b|\bissues? arrest warrants?\b"),
    ("denied", "Denial", r"\b(?:den(?:y|ies|ied)|refutes?|retract\w*|debunk\w*|baseless)\b|\b(?:dismiss(?:es|ed)|rejects?|rejected) (?:[\w'’-]+ ){0,3}(?:claims?|allegations?|accusations?|reports?)\b"),
    ("disputed", "Account disputed", r"\bnot (?:naval |sea )?mines\b|\bnot (?:traced|launched|linked) (?:to|from)\b|\black(?:s|ing)? evidence\b|\b(?:is|are) lying\b|\b(?:contradicts?|disputes?|disputed|(?:challenges?|challenged)(?!(?: [\w'’-]+){1,3} to\b)|casts? doubt)\b"),
    ("answered", "Response", r"\b(?:retaliat(?:es|ed)|strikes? back|hits? back|launch(?:es|ed) (?:retaliatory|counter)\w*|responds? with)\b"),
    ("threat", "Warning or threat", r"\b(?:threaten(?:s|ed)?" + AT_RISK + r"|(?<!experts )(?<!analysts )(?<!agencies )(?:warns?|warned)|vow(?:s|ed)?(?! to (?:restore|support|continue|rebuild|work|protect|prevent|boost|improve|help|keep|stand|end|pursue)\b)|ultimatum)\b|\bwill (?:meet|face|draw) (?:\w+ ){0,3}respon[sd]e?\b|\btells? .{3,45} (?:to|not to) (?:stay|leave|keep|stop|halt|withdraw|evacuate|move)\b"),
    ("sent", "Envoys sent", r"\b(?:sends?|to send|sending|dispatch(?:es|ed)?|orders?|will send)\b.{0,45}\b" + r"(?:delegations?|envoys?|emissar(?:y|ies)|politicians?|negotiators?|mediators?|ministers?)\b|\bto send [A-Z]\w+(?:[ -][A-Z]\w+)+ to\b"),
    ("arrived", "Arrival", r"\b(?:arrives?|arrived|lands?|landed|touch(?:es|ed) down)\b(?! (?:in|as) time| near\b)|\breceives? (?:the )?(?:bod(?:y|ies)|remains)\b|\bdelegation (?:is )?in [A-Z]\w+"),
    ("met", "Talks held", r"\b(?:meets|met|(?<!to )(?<!set )meet(?! in focus)|(?<!to )holds? (?:\w+ )?(?:talks|meeting)|begins? talks|(?<!for )(?<!ahead of )talks with|(?<!to )(?:hosts|hosted|welcomes|welcomed)(?= [A-Z])|talks (?:begin|began|start|started|resume|resumed|open|opened))\b(?! (?:demand|target|need)s?)"),
    ("agreed", "Agreement", r"\b(?:agrees?|agreed)\b (?:to|on|with)\b|\b(?:reach(?:es|ed)?|signs?|signed|seals?|strikes?|struck|clinch\w*|finali[sz]\w*) (?:\w+ ){0,4}(?:deals?|agreements?|accords?|pacts?|treat(?:y|ies)|memorandum)\b"),
    ("truce", "Truce or pause", r"\b(?:ceasefire|truce)\b.{0,30}\b(?:takes? (?:effect|hold)|begins?|starts?|holds?)\b|\b(?:announces?|declares?|agrees?|begins?|enters?|accepts?|extends?)\b.{0,30}\b(?:ceasefire|truce|pause)\b|\b(?:pauses?|suspends?|freez(?:es|ing)|calls? off) (?:\w+ ){0,3}(?:protests?|attacks?|strikes?|operations?)\b"),
    ("rejected", "Rejection", r"\b(?:rejects?|rejected|refuses?|refused|turns? down|walks? out|collaps(?:es|ed)|breaks? down|broke down)\b"),
    ("ruled-out", "Plan ruled out", r"\brul(?:es|ed) out\b|\bno (?:immediate |current )?plans?\b"),
    ("alert", "Forces moved or on alert", r"\b(?:highest level|high alert|combat readiness|on alert|state of emergency|mobili[sz]\w+(?! (?:supporters|protest\w*|crowds)))\b|\b(?:deploys?|redeploys?|(?:has|have|had|are|were|is|was) (?:been )?deployed)\b|\btighten\w* security\b|\breinforce(?:s|d|ments)\b"),
    ("evacuation", "Evacuation call", r"\bevacuation (?:orders?|warnings?|calls?)\b|\b(?:urges?|orders?|calls? for|warns?)\b.{0,40}\bevacuat\w+"),
    ("offensive", "Operation launched", r"\b(?:launch(?:es|ed)|begins?|began|starts?|started|mounts?)\b.{0,30}\b(?:operations?|offensives?|invasion|incursion|assault|campaign)\b|\bground (?:troops|forces|invasion)\b.{0,20}\b(?:enter\w*|begins?|cross\w*)\b"),
    ("closed", "Closure or disruption", r"\b(?:clos(?:es|ed)(?! (?:\w+ )?(?:in|lower|higher|up|down|at|flat|with|above|below)\b)|closure|shuts?|shut down|shutdown|halts?|halted|suspend(?:s|ed) (?:\w+ ){0,3}(?:exports?|flights?|operations?|shipping|traffic|transit|production)|grinds? to a halt)\b|\bblocks? (?:\w+ ){0,3}(?:roads?|port|strait|border|airport)\b|\bevacuat(?:es|ed|ing)\b|\b(?:disrupts?|disrupted|paraly[sz]es?|cripples?) (?:[\w'’-]+ ){0,3}(?:airport|port|traffic|shipping|roads?|flights?|exports?)\b"),
    ("continues", "Continues despite it", r"\bcontinues? (?:\w+ ){0,2}(?:despite|after)\b"),
    ("reopened", "Reopening", r"\b(?:reopen\w*|resum(?:es|ed) (?!talks)\w+|restor(?:es|ed))\b"),
    ("sanctions", "Sanctions", r"\b(?:sanctions?|(?<!-)sanctioned|blacklists?|(?<!-)designat(?:es|ed))\b (?!relief|waiver)(?=\w)"),
    ("decided", "Decision or vote", r"\b(?:approves?|approved|pass(?:es|ed) (?:\w+ ){0,3}(?:law|bill|resolution|budget|motion|vote)|(?:raises?|cuts?|hikes?) (?:\w+ ){0,2}(?:output|production|rates?)|votes? (?:to|for|against|in)|voted|ratif(?:y|ies|ied)|sworn in|elects?|elected|appoints?|appointed|names? new)\b"),
    ("resigned", "Resignation or removal", r"\b(?:resigns?|resigned|resignation|steps? down|sacks?|sacked|dismiss(?:es|ed) (?:\w+ )?(?:minister|chief|commander|head)|ousts|(?:is|was|been|are|were) ousted|ousted (?:as|by|from))\b"),
    ("arrested", "Arrests or seizure", r"(?<!blast )(?<!the )\barrests?\b(?! (?:are|is|were|warrants?|of|over (?!\d)|in)\b)|\b(?:arrested|detains?|detained|seiz(?:es|ed)|captur(?:es|ed))\b"),
    ("freed", "Release or rescue", r"\b(?:frees|freed|releases? (?:\w+ ){0,2}(?:hostages?|prisoners?|detainees?|crew|sailors?)|rescue[sd]?|evacuated safely)\b"),
    ("executed", "Execution", r"\b(?:executes|executed|hangs|hanged)\b(?! (?:plan|strike|attack|operation|order)s?\b)"),
    ("expelled", "Expulsion", r"\b(?:expels?|expelled|recalls? (?:its |\w+ )?(?:ambassador|envoy)|cuts? (?:diplomatic )?ties|severs? (?:diplomatic )?(?:ties|relations))\b"),
    ("foiled", "Plot foiled", r"\b(?:foil(?:s|ed)?|thwart(?:s|ed)?)(?! (?:all |any |the |a )?threats?\b)\b"),
    ("air-defence", "Air defences respond", r"\bair defen[cs]es? (?:\w+ ){0,2}(?:respond\w*|confront\w*|engag\w+|deal\w*)\b"),
    ("acknowledged", "Acknowledgement", r"\b(?:confirms?|confirmed|acknowledges?|acknowledged)\b(?! (?:dead|killed|kill|case))"),
    ("intercepted-missile", "Missile intercepted", INTERCEPT + r"(?:[^\s,;:]+,? ){0,6}(?:missiles?|rockets?)\b|\bmissiles?\b.{0,60}\bintercepted\b"),
    ("intercepted-drone", "Drones intercepted", INTERCEPT + r"(?:[^\s;:]+ ){0,6}(?:drones?|uavs?)\b|\bdrones?\b.{0,60}\bintercepted\b"),
    ("withdrew", "Withdrawal", r"\b(?:withdraws?|withdrew|pulls? out|pulled out)\b"),
    ("clashes", "Clashes", r"\bclash(?:es|ed|ing)?\b|\b(?:battles?|battling|fighting)\b|\bgunfire (?:erupts?|breaks? out|exchanged?)\b|\bexchange of (?:gun)?fire\b"),
    ("inquiry", "Investigation", r"(?<!demands )(?<!demand )(?<!calls )(?<!urged )(?<!asked )\bto (?:probe|investigate)\b|\binvestigates\b|\b(?:launch(?:es|ed)|opens?|opened|orders?|ordered|forms?|formed)\b.{0,25}\b(?:probe|investigation|inquiry|committees?)\b|\b(?:probe|investigation|inquiry) (?:finds?|found|concludes?|concluded)\b"),
    ("inquiry-sought", "Investigation sought", r"\b(?:seeks?|calls? for|demands?|urges?)\b.{0,30}\b(?:probe|investigation|inquiry)\b"),
    ("figure-killed", "Senior figure killed", r"\b(?:kill(?:s|ed)?|assassinat(?:es|ed)|slain)\b(?:(?!\bas\b|\bafter\b).){0,70}\b(?:commanders?|chiefs?|leaders?|generals?|scientists?)\b|\b(?:commanders?|chiefs?|leaders?|generals?|scientists?)\b(?:(?!\bsays?\b|\bsaid\b|\bafter\b|\bas\b).){0,60}\b(?:killed|assassinated|slain)\b"),
    ("deaths", "Deaths reported", r"\b(?:kills?|killed|dead|fatalities|dies|died|slain|assassinat(?:es|ed))\b"),
    ("missing", "People missing", r"\bmissing\b"),
    ("sunk", "Ship lost", r"\b(?:sinks|sank|sunk|capsiz\w*)\b"),
    ("market", "Market reaction", r"\b(?:oil|crude|brent|gold|stocks?|shares|gas)\b(?: prices?)? (?:falls?|fell|drops?|dropped|slides?|slid|jumps?|jumped|surges?|surged|rises?|rose|tumbles?|plunges?|soars?|gains?|climbs?)\b|\bbrent tops\b"),
))
ORDINALS = ("", "", "second", "third", "fourth", "fifth", "sixth")
AGAIN = re.compile(r"\b(second|third|fourth|fifth|sixth|another|fresh|new|renewed|(?:two|three|four|\d+) more)\s+(?:[\w'’-]+\s+){0,2}(?:attacks?|strikes?|airstrikes?|waves?|barrages?|raids?|" + SHIPS + "|" + WEAPONS + "|" + PLACES + r")\b", re.I)
AGAIN_GAP = 6 * 3600     # "two more tankers" in two papers minutes apart is one report, not two
ATTACK_SAID = re.compile(r"\b(?:attack\w*|strikes?|airstrikes?|struck|raids?|barrages?|shelling|bomb(?:s|ed|ing)|(?:hit|targeted) (?:by|with) (?!mines?)|" + WEAPONS + r")\b", re.I)
PLACE_COUNT = re.compile(r"\b(?:hit|struck|strikes?|attack\w*|target\w*)\b(?: (?:on|at|against|in|also|least|about|some|over|more|than|nearly)){0,3} " + _NUM + r" (?:(?!(?:at|in|near|on|by|from|outside|inside|killed|dead|wounded|injured|people)\b)\w+ ){0,2}?" + PLACES + r"(?<=s)\b", re.I)
SHIP_COUNT = re.compile(r"(?<![\w$€£.,])" + _NUM + r"\s+(?:(?!more\b|as\b|and\b|after\b|in\b|on\b|off\b|by\b|of\b|for\b|to\b|when\b|killed\b|dead\b)[\w'’-]+\s+){0,2}?" + SHIPS + r"\b", re.I)
A_SHIP = re.compile(r"\b" + SHIPS + r"\b", re.I)
HIT = re.compile(r"\b(?:hit|struck|strikes?|attack\w*|target\w*|ablaze|fires?|explod\w*|mines?|seized|sinks?|sank)\b", re.I)
SKIP = re.compile(r"^[^:]{3,40}\b(?:latest|live)\s*:|\b(?:latest|live) updates\b|^(?:middle east|iran|gulf|yemen)(?: \w+)? (?:war|crisis|conflict)\b[^:]*:|\bkey takeaways\b|\bwhat to know\b|\bat a glance\b"
                  r"|^(?:opinion|analysis|explainer|why|how|what|will|can|should|is|are|inside)\b|^the (?:\d+ )?(?:hours?|days?|story|making|rise|fall)\b|\bin (?:pictures|photos|maps)\b|\?\s*$", re.I)
# Reported as a possibility, not a step: "Macron expected to visit", "Iran could close Hormuz".
NOT = re.compile(r"\b(?:(?:did|does|do|is|was|were|are|has|have|had|wo|ca)n['’]?t|not|no|never|without)\b(?:\s+(?!(?:as|after|while)\b)[\w'’-]+){0,3}\s*$|\b(?:that|which|who)\s+(?:is|was|are|were|has|have|had)\s*$|\b(?:bids?|plans?|efforts?|attempts?|moves?|calls?|demands?|pressure|urged|asked|refus\w+|fail\w*)\s+to\s*$", re.I)     # what stands before a step that did not happen
# "Renewed Iran strike risk" fears an attack; nobody has made one.
FEARED = re.compile(r"\b(?:another|new|renewed|fresh|more|second)\s+(?:[\w’'-]+\s+){0,3}(?:strike|attack|war|invasion)s?\s+(?:risks?|fears?|threats?|jitters|worries|concerns?)\b"
                    r"|\b(?:risks?|fears?|threat|prospect|possibility)\s+of\s+(?:[\w’'-]+\s+){0,4}(?:strike|attack|war|invasion)s?\b", re.I)
MAYBE = re.compile(r"\b(?:could|may|might|would|if|expected to|set to|seeks? to|urges?|calls? (?:for|on)|wants?|considers?|mulls?|ahead of|fears? of)\b", re.I)
# What a story already knows from a headline that says it in passing: that people died, and who struck.
DEADLY = re.compile(r"\b(?:kill\w*|dead(?:ly)?|deaths?|died|slain|fatal\w*)\b", re.I)
ATTACKER = re.compile(r"\b(?:israeli?|idf|us|u\.s\.|american|saudi(?:-led)?|iran(?:ian)?|irgc|houthis?|hezbollah|hamas|turkish|russian|syrian|iraqi)(?: coalition)?(?: [\w-]+)?"
                      r" (?:strikes?|airstrikes?|attacks?|raids?|fire|shelling|bombing|missiles?|drones?)\b", re.I)
BACKGROUND_TOLL = re.compile(r"\b(?:that|which|who) (?:ha[sd] |have |also )?(?:kill|wound|injur|left|claim)\w*|\bso far\b|\bbod(?:y|ies) of\b|\bbrings? home\b", re.I)
VIOLENT = {"toll", "another", "ships", "places", "deaths", "figure-killed", "missing", "number-change"}
UNIT_LABEL = {"deaths": "Deaths", "injured": "Injured", "missing": "Missing", "casualties": "Casualties"}
# What stands behind the news in a headline: "Oil steadies after ...", "... amid protests". It adds nothing by itself.
BACKDROP = re.compile(r",? \b(?:after|amid|following|since|in wake of|in the wake of|days after|hours after|ahead of|before|despite)\b", re.I)
UP_TO = {"dozens": 99, "scores": 199, "hundreds": 999}      # 40 injured is no rise on "dozens"
WHOLE = {"denied", "disputed", "ruled-out", "blamed", "continues", "evacuation", "inquiry-sought"}    # these read the whole headline
HEDGED = re.compile(r"\b(?:suspected|reported|reportedly|alleged|allegedly|apparent|possible|claims?|says?)\b", re.I)


def figures(title):
    """The people a headline counts: {"deaths": (5, "5", False)}."""
    return casualty_figures(title)


DISASTER = re.compile(r"\b(?:earthquakes?|quakes?|floods?|flooding|cyclone|storm|tsunami|landslides?|dam collapse)\b", re.I)


def of_the_war(n, title, before=0):
    """A figure in the thousands counts a war or a year, not this event: nine killed today, 74,956 since the war began. A disaster
    can kill thousands, and a toll can climb there, though not to a hundred times what it was."""
    return n >= 1000 and (before < 100 or n >= 100 * before) and not DISASTER.search(title) and not (before and claims.RISING.search(title) and n < 100 * before)


def rises(unit, new, old):
    """A figure above the last one. "More than 40", then "43", is the same count told more exactly."""
    if not old[1].isdigit():
        return new[0] > UP_TO[old[1]]
    return new[0] > old[0] * (1.35 if old[2] or not new[1].isdigit() else 1)


def first_clause(title):
    """The part of "Houthis hit port; Saudi Arabia vows response" that is this story. A second part about the same place stays."""
    head, _, rest = title.partition(";")
    if not rest or len(head.split()) < 4:
        return title.replace(";", ",")
    return head if claims.ideas(rest)[2] - claims.ideas(head)[2] else title.replace(";", ",")


def _ships(title):
    if not HIT.search(title):
        return 0
    counts = [n for m in SHIP_COUNT.finditer(title) if (n := _value(m[1])) < 100
              and (HIT.search(" ".join(title[m.end():].split()[:6])) or HIT.search(" ".join(title[:m.start()].split()[-4:])))]
    return max(counts, default=1 if A_SHIP.search(title) else 0)


SINCE_DAY = re.compile(r"\bsince (?:early |late )?\w+day\b", re.I)       # "four tankers hit since early Friday" is this news, "12 since August" is not
ON_STRIKE = re.compile(r"\b(?:workers|staff|unions?|crews?|nurses|doctors|teachers|drivers|pilots|walkout)\b(?:(?!\b(?:says?|said|after|as|condemn\w*|warn\w*)\b)[^;:])*\bstrike\b", re.I)       # not "aid workers say strikes hit 3 hospitals"


def _places(title):
    """"attacks on 3 power stations" -> 3."""
    if ON_STRIKE.search(title):
        return 0
    return max((n for n in map(_value, PLACE_COUNT.findall(title)) if n < 100), default=0)


def _value(word):
    return int(word.replace(",", "")) if word[0].isdigit() else NUMBER_WORDS[word.lower()]


@lru_cache(maxsize=8192)
def steps(title):
    """The steps a headline reports, as {kind: label}. One in a "could", a "calls for" or an "after" clause is not one."""
    ends = [m.start() for rule in (MAYBE, BACKDROP) if (m := rule.search(title)) and len(title[:m.start()].split()) >= (3 if rule is BACKDROP else 0)]
    text = title[:min(ends)] if ends else title
    maybe = MAYBE.search(title)
    said = title[:maybe.start()] if maybe else title
    found = {}
    for kind, label, rule in STEPS:
        where = title if kind in {"evacuation", "inquiry-sought"} else said if kind in WHOLE else text
        m = rule.search(where)
        while kind == "closed" and m and m[0].lower() == "evacuated":
            before = where[:m.start()]
            if not (STRIKE_TARGET.search(before) or STRIKE_BEFORE.search(before) and TARGET_AFTER.match(where, m.end())):
                break
            m = rule.search(where, m.end())
        if m and (kind in WHOLE - {"blamed", "continues"} or not NOT.search(where[:m.start()])):
            if kind == "clashes" and re.search(r"\bas\b", where[:m.start()]):    # "... as fighting intensifies in Yemen"
                continue
            if kind == "arrived" and re.search(WEAPONS, where[:m.start()], re.I):   # a missile that lands is no arrival
                continue
            found[kind] = label
    if "denied" in found:      # what is denied did not happen: "Coalition rejects claims it ordered evacuation"
        for kind in ("rejected", "claimed", "evacuation", "closed"):
            found.pop(kind, None)
    return found


def _who(text):
    ideas = claims.ideas(text)
    return frozenset(ideas[2]) | (frozenset(ideas[0]) & (claims.ACTORS | {"militia"}))


def _again(m):
    """"Two more tankers" and "2 more oil tankers" are one phrase, "three more tankers" and "another attack" are others."""
    count = NUMBER_WORDS.get((word := m[1].lower().split()[0]), word)
    what = next((name for name, rule in (("ship", SHIPS), ("place", PLACES), ("weapon", WEAPONS)) if re.search(rf"\b{rule}\b", m[0], re.I)), "attack")
    return ("new" if count in {"another", "fresh", "new", "renewed"} else str(count), what)


@lru_cache(maxsize=8192)
def _said(title):
    return frozenset().union(*claims.ideas(title))


def retold(title, earlier):
    """The same news in other words: "Coalition intercepts missile" after "Saudi forces down missile". A new step brings something that
    no earlier headline had; a retelling shares three quarters of its ideas with one of them and adds at most two."""
    mine = _said(title)
    return bool(mine and earlier) and max(len(mine & other) for other in earlier) >= .75 * len(mine) and len(mine - frozenset().union(*earlier)) <= 2


def accusation(title):
    """Who blames whom: "Kataib Hezbollah accuses US of killing four" -> ({militia}, {us}). A new accuser or accused is a new step."""
    m = re.search(r"\b(?:blames?|blamed|accuses?|accused|holds?)\b", title, re.I)
    if m and m[0].lower() in {"accused", "blamed"} and re.match(r" (?:of|for)\b", title[m.end():]):
        return frozenset(), _who(title[:m.start()])       # "Iran accused of ..." names no accuser
    if m:
        return _who(title[:m.start()]), _who(re.split(r"\b(?:of|for|over|responsible)\b", title[m.end():])[0])
    if (m := re.search(r", ([^,]{3,40}) (?:says?|said)$", title, re.I)) and ATTACKER.search(title, 0, m.start()):      # "Iran attacks carrier, Qatar says"
        return _who(m[1]), frozenset()
    m = re.search(r"\b(?:says?|said)\b", title, re.I)
    return (_who(title[:m.start()]), frozenset()) if m and ATTACKER.search(title, m.end()) else (frozenset(), frozenset())


def bundles(title):
    """Two events in one headline: "Israeli strikes kill 4 in Gaza, Houthis target Saudi power stations"."""
    parts = re.split(r",\s+(?:as |while )?", title)
    if len(parts) == 2 and SAME_SPEAKER.match(parts[1]):      # "IRGC says four killed, vows response" is one speaker
        return False
    if len(parts) != 2 or any(len(part.split()) < 4 for part in parts) or SPEAKER_TAIL.match(parts[1]):
        return False
    if claims.ideas(parts[0].split()[-1])[2] and claims.ideas(parts[1].split()[0])[2]:      # "blames US, Israel for strike" is a list
        return False
    a, b = map(claims.ideas, parts)
    return bool(a[2] and b[2] and a[0] and b[0]) and not a[2] & b[2]


SAME_SPEAKER = re.compile(r"(?:vows?|says?|warns?|urges?|threatens?|calls?|blames?|accuses?|rejects?|denies|claims?|orders?|demands?|pledges?|tells?|rules? out|kills?|wounds?|injur\w+|leav\w+)\b", re.I)
SPEAKER_TAIL = re.compile(r"(?:[\w.'’-]+ ){1,4}(?:says?|said|reports?|warns?|confirms?|announces?)\b", re.I)


def roundup_list(title):
    """"Five killed in Iraq, drones target Kuwait, tankers struck off Oman": three clauses about different places."""
    parts = [part for part in title.split(", ") if len(part) >= 12]
    places = [found for part in parts if (found := claims.ideas(part)[2])]
    return len(parts) >= 3 and any(not a & b for i, a in enumerate(places) for b in places[i + 1:])


def skipped(row):
    title = row.get("title") or ""
    return bool(SKIP.search(title)) or bundles(title) or roundup_list(title) or row.get("label") in {"analysis"} or not digest_eligible(row) or claims.reacts(title)


# Steps that papers word in many ways, so a new word alone is not news. An act such as an arrest or an arrival always counts.
WORDED = {"blamed", "threat", "alert", "clashes", "figure-killed", "inquiry-sought", "evacuation", "intercepted-missile", "intercepted-drone", "air-defence", "acknowledged"}
STRIKERS = {"israel", "us"}
# A step that shows an earlier one has happened: a report of the arrival that comes in after the talks were held is late, not new.
IMPLIES = {"air-defence": {"intercepted-missile", "intercepted-drone"}, "intercepted-missile": {"air-defence"}, "intercepted-drone": {"air-defence"}, "toll": {"deaths"}, "arrested": {"legal"}, "charged": {"legal"}, "executed": {"deaths"}, "evacuation": {"threat"}, "arrived": {"sent"}, "met": {"sent", "arrived"}, "agreed": {"sent", "arrived", "met"}, "ruled-out": {"denied"}, "denied": {"ruled-out"}}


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
    out, known, tolls, ships, places, again, last_again, earlier, accusers, accused, sides, started = [], set(), {}, 0, 0, 1, {}, [], set(), set(), set(), False
    topic = headline or (str(members[0].get("title") or "") if members else "")
    for i, row in enumerate(members):
        title = first_clause(" ".join(str(row.get("title") or "").split()))
        title = re.sub(r"\b([2-6])(?:nd|rd|th)\b", lambda m: ORDINALS[int(m[1])], title)
        found, counts, hit, spots = dict(steps(title)), figures(title), _ships(title), _places(title)
        counts = {unit: n for unit, n in counts.items() if not of_the_war(n[0], title, tolls.get(unit, (0,))[0])}
        total, running = bool(claims.TOTAL.search(title)), claims.running(title)
        if total and (started or running or claims.DAY_TOTAL.search(title)):       # a first report of "40 killed in deadliest attack since truce" does give its toll
            counts = {}       # "214 killed since August" can say that people died, never how many died here
        if running and not SINCE_DAY.search(title):
            hit = spots = 0
        if not counts and (running or not total) and "deaths" in figures(title):
            found.pop("deaths", None)     # "10,000 killed by Israel" counts a war
        blamer, blamed = accusation(title)
        side = _who(" ".join(title.split()[:2]))       # who acts: "Israel intercepts Iranian missiles" after "Iran fires missiles" is news
        said = title[:min((m.start() for m in (MAYBE.search(title), BACKDROP.search(title)) if m), default=None)]     # "No immediate plan for new strikes" is no new strike
        more = [m for m in AGAIN.finditer(FEARED.sub("", said)) if A_SHIP.search(topic if started else f"{topic} {title}") or not A_SHIP.search(m[0])] if not {"threat", "ruled-out"} & found.keys() else []
        nth = max((ORDINALS.index(m[1].lower()) for m in more if m[1].lower() in ORDINALS), default=0)
        at = _seconds(row.get("t"))
        # "Another", "new" and "two more" name no number, so the same phrase soon after is the same news.
        phrases = {_again(m) for m in more if m[1].lower() not in ORDINALS}
        anew = nth > again or any(p not in last_again or (at or 0) - last_again[p] > AGAIN_GAP for p in phrases)
        first_told = [unit for unit in counts if unit not in tolls]
        grown = next((unit for unit, n in counts.items() if unit in tolls and rises(unit, n, tolls[unit])), None)
        away = claims.different_targets(headline or topic, title) or bool(headline) and (claims.elsewhere(headline, title) or claims.other_country(headline, title) or another_front(headline, title))
        aside, new = away or skipped({**row, "title": title}), None
        if started and not aside:
            if grown and "deaths" not in first_told:
                new = ("number-change", f"{grown} {tolls[grown][1]} to {counts[grown][1]}")
            elif first_told and (first_told[0] not in known or counts[first_told[0]][0] >= 3) and not BACKGROUND_TOLL.search(title):
                new = ("toll", f"{UNIT_LABEL[first_told[0]]}: {counts[first_told[0]][1]}")
            elif anew:
                new = ("another", "Another interception" if re.search(INTERCEPT, said, re.I) else "Another attack" if ATTACK_SAID.search(said) else "Another incident")
            elif ships and hit > ships:
                new = ("ships", f"{hit} ships affected")
            elif places and spots > places:
                new = ("places", f"{spots} sites reported hit")
            else:
                fresh = [(kind, label) for kind, label in found.items() if kind not in known or (kind == "blamed" and (blamer - accusers or blamed - accused))]
                # Another side acting, or another accuser, is news however alike the words are.
                other_side = blamer - accusers and accusers if "blamed" in dict(fresh) else side and not side & sides
                # A direct threat of another attack changes an existing claim even if
                # every named actor and target is the same.
                renewed = "threat" in dict(fresh) and re.search(r"\bthreatens? (?:another|further|more)\b", title, re.I)
                again_told = not (other_side or renewed) and retold(title, earlier)
                new = next((step for step in fresh if not (again_told and step[0] in WORDED)), None)
            # "Israeli strikes kill six in Gaza ahead of Eisenkot-Trump talks" is no step in the talks.
            if new and new[0] in VIOLENT and not (claims.ideas(claims.LOOKING_AHEAD.sub("", title))[0] & claims.ideas(topic)[0]) - claims.ACTORS:
                new = None
                aside = True
        elif started and grown and not away and claims.reacts(title) and counts[grown][0] <= 3 * tolls[grown][0]:
            new = ("number-change", f"{grown} {tolls[grown][1]} to {counts[grown][1]}")       # "Hamas slams Israel after strikes kill 14"
            tolls[grown] = counts[grown]
        if new:
            out.append((i, *new))
        if aside:
            continue       # a figure or a step first met in a condemnation or a round-up is credited to the report that states it
        if not started:
            topic += " " + title
            out.append((i, "first", "First report"))
        earlier.append(_said(title))
        sides |= side
        started = True     # the first report of this event, which a report from elsewhere can precede, is where the story starts
        known |= set(found).union(*(IMPLIES.get(kind, ()) for kind in found))
        known |= {"deaths"} if DEADLY.search(title) and not running else set()
        known |= {"blamed"} if ATTACKER.search(title) and not HEDGED.search(title) else set()
        accusers |= blamer
        accused |= blamed
        again = max(again, nth, hit)
        last_again.update(dict.fromkeys(phrases, at or 0))
        ships, places = max(ships, hit), max(places, spots, 1 if re.search(PLACES, title, re.I) else 0)
        for unit, n in counts.items():
            tolls[unit] = max(n, tolls.get(unit, (0, "", False)))
            known.add(unit)
        if not total and (n := named_dead(title)) > tolls.get("deaths", (0,))[0]:     # "Commander, 3 Iranians killed" names four, so a later "three killed" is no news
            tolls["deaths"] = (n, str(n), False)
    return out or [(0, "first", "First report")]


def _seconds(t):
    try:
        return datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
