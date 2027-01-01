"""Article-level constraints and reporting independence for the regional digest."""
from collections import defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
import re
import unicodedata

from incident_sites import incident_site
from maritime_incidents import leader_group

# Distinguish comparable decisions, direction changes and named subjects before
# computing similarity. Leave tracked legislative stages to the development model.
ACTIONS = {
    "sanctions": (r"impos\w*|introduc\w*|add(?:s|ed)?|expand\w*|tighten\w*", r"lift\w*|eas(?:e|es|ed|ing)|remov\w*|end(?:s|ed)?"),
    "rates": (r"rais\w*|hik\w*|increas\w*", r"cut\w*|lower\w*|reduc\w*", r"hold\w*|keeps?|unchanged"),
    "border": (r"clos\w*|shutdown|shut\w*|suspend\w*", r"reopen\w*|open\w*|resum\w*"),
    "shipping": (r"seiz\w*|detain\w*|confiscat\w*", r"clos\w*|shut\w*|blockad\w*", r"releas\w*"),
    "trade": (r"exports?", r"imports?"),
    "decision": (r"approv\w*|accept\w*|adopt\w*|endors\w*", r"reject\w*|veto\w*|refus\w*"),
    "transport": (r"suspend\w*|halt\w*|cancel\w*", r"resum\w*|restart\w*|restor\w*"),
}
CONTEXTS = {"decision":r"project|budget|proposal|agreement|plan|bill|treaty|resolution|deal|law|motion",
            "transport":r"flights?|shipping|service|services|travel|traffic","sanctions":r"sanctions?|embargo", "rates":r"rates?|bps|basis points",
            "border":r"border|crossing|airport|airspace", "shipping":r"strait|tanker|vessel|ship|shipping",
            "trade":r"trade|exports?|imports?"}
SUBJECT = re.compile(r"^(?:The )?([A-Z][\w-]*(?:\s+[A-Z][\w-]*){0,3})\s+"
                     r"(hikes?|cuts?|raises?|lowers?|holds?|announces?|unveils?|launches?|signs?|"
                     r"approves?|rejects?|bans?|closes?|opens?|suspends?|resumes?|imposes?|lifts?)\b")
NUMBER = re.compile(r"(\d+(?:\.\d+)?)\s*(%|percent\b|bps\b|basis points\b|[- ]?magnitude\b)", re.I)


ACTOR_ALIASES = {"european union":"eu", "united states":"us", "united nations":"un",
                 "united arab emirates":"uae", "united kingdom":"uk", "türkiye":"turkey",
                 "tehran":"iran", "riyadh":"saudi arabia", "ankara":"turkey", "cairo":"egypt",
                 "baghdad":"iraq", "beirut":"lebanon", "damascus":"syria", "doha":"qatar"}


@lru_cache(maxsize=4096)
def signatures(title):
    facts = {}
    subject = SUBJECT.match(title)
    if subject:
        name = subject[1].casefold()
        facts["actor:" + subject[2]] = ACTOR_ALIASES.get(name, name)
    partner = re.search(r"\b(?:agreement|deal|treaty|pact|talks) with ([A-Z][\w-]*(?: [A-Z][\w-]*){0,2})", title)
    if partner:
        name = partner[1].casefold()
        facts["counterparty"] = ACTOR_ALIASES.get(name, name)
    lower = title.casefold()
    if group := leader_group(title):
        facts["leader-group"] = group
    if site := incident_site(title):
        facts["attack-site"] = site
    # Split differently described incidents even when the location, actors
    # and timing match. Mixed headlines do not establish either subtype.
    # Distinguish the target from the attacker. A Saudi-led strike at a
    # Yemeni port is not a strike on a Saudi port, even with the same actors.
    # Mixed roundups cannot establish a single target.
    if re.search(r"\b(?:blast\w*|attacks?|attacked|strikes?|struck|hits?|ablaze|target\w*|drone\w*|missiles?)\b", lower):
        cities = {name.replace("jizan", "jazan") for name in re.findall(
            r"\b(?:jizan|jazan|jeddah|yanbu|fujairah|ras tanura|ras laffan|hodeidah|aden|basra|duqm)\b", lower)}
        if len(cities) == 1:
            facts["incident-city"] = next(iter(cities))
        owners = set(re.findall(
            r"\b(saudi|yemen|iran|iraq|oman|emirat|kuwait|qatar|bahrain)(?:i|ian)?(?: arabia)?(?:['’]s)? "
            r"(?:red sea |gulf |oil |commercial )?ports?\b", lower))
        if len(owners) == 1:
            facts["port-country"] = next(iter(owners))
    incident_types = [key for key, pattern in (
        ("drone", r"\b(?:drones?|uavs?)\b"),
        ("missile", r"\bmissiles?\b"),
    ) if re.search(pattern, lower)]
    if len(incident_types) == 1 and re.search(r"\b(?:intercept\w*|down(?:s|ed)?|shoots? down|shot down|attacks?|strikes?|fires?|fired)\b", lower):
        facts["incident-type"] = incident_types[0]
    if re.search(r"\b(?:tankers?|vessels?|ships?)\b", lower):
        if re.search(r"\b(?:struck|hit|targeted|projectile|collision|attacked|damaged)\b", lower):
            facts["shipping-context"] = "incident"
        elif re.search(r"\b(?:traffic|transits?|flows?|more|fewer|capacity|throughput)\b", lower):
            facts["shipping-context"] = "traffic"
        crew = re.search(r"\b(\d{1,3}) (?:[a-z-]+ )?(?:sailors|crew(?: members)?|seafarers)\b", lower)
        if crew:
            facts["people-aboard"] = crew[1]
    if re.search(r"\b(?:attacks?|strikes?|targets?|evacuate)\b", lower):
        if re.search(r"\b(?:threatens?|threatened|vows?|warns?|evacuate)\b", lower):
            facts["action-stage"] = "warning"
        elif re.search(r"\b(?:claims?|claimed|reports?|reported|launched|carried out)\b", lower):
            facts["action-stage"] = "reported"
    portfolio = re.search(r"\b(health|finance|energy|oil|foreign|interior|education|trade|defence|defense) ministers?\b", lower)
    if portfolio:
        facts["portfolio"] = portfolio[1].replace("defense","defence")
    for domain, patterns in ACTIONS.items():
        if re.search(r"\b(?:" + CONTEXTS[domain] + r")\b", lower):
            hits = [i for i, pat in enumerate(patterns) if re.search(r"\b(?:" + pat + r")\b", lower)]
            if len(hits) == 1:
                facts[domain] = hits[0]
    # Count the object of a report, not changing estimates of casualties or costs.
    # A numbered fleet is distinct from one vessel even when every place name matches.
    for number, unit in re.findall(
            r"\b(\d[\d,]*|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
            r"(?:(?:oil|military|commercial|cargo|passenger)\s+)?"
            r"((?:super)?tankers?|vessels?|ships?|operations?|flights?|contracts?|agreements?)\b", lower):
        digits = "zero one two three four five six seven eight nine ten".split()
        quantity = str(digits.index(number)) if number in digits else number.replace(",", "")
        kind = "vessel" if unit.endswith(("tanker","tankers","ship","ships")) else unit.rstrip("s")
        facts["count:" + kind] = quantity
    if re.search(r"\b(?:(?:super)?tanker|vessel|ship)\b", lower) and not re.search(
            r"\b(?:(?:super)?tankers|vessels|ships)\b", lower):
        facts.setdefault("count:vessel", "1")
    magnitude = re.search(r"\bmagnitude\s+(\d+(?:\.\d+)?)", lower)
    if magnitude:
        facts["magnitude"] = magnitude[1]
    for n, unit in NUMBER.findall(lower):
        unit = {"percent":"%", "basis points":"bps"}.get(unit, unit.lstrip("- "))
        facts[unit] = n
    return facts


def conflict(a, b):
    left, right = signatures(a), signatures(b)
    if not left or not right:
        return False
    return any(left[k] != right[k] for k in left.keys() & right.keys())


def words(text):
    return re.findall(r"[^\W_]+", "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                                           if not unicodedata.combining(c)))


def copy_signature(row):
    return _copy_signature(row.get("title") or "", row.get("summary") or "")


# What a republisher adds around someone else's headline: a column name before it or a publisher credit after it.
HEADLINE_FRAME = re.compile(r"^(?:mideast stocks|markets|exclusive|breaking|update \d|analysis|factbox|report)\s*[:|-]+\s*"
                            r"|\s+[-|–—]\s+[^-|–—]{2,40}$|:\s*report$", re.I)


SPELLINGS = dict(zip("two three four five six seven eight nine ten eleven twelve".split(), map(str, range(2, 13))), turkiye="turkey", govt="government")


@lru_cache(maxsize=1024)
def _copy_signature(title, summary):
    order = tuple(SPELLINGS.get(w, w) for w in words(HEADLINE_FRAME.sub("", title)))
    head = frozenset(order)
    lead = words(summary)[:60]
    # A boilerplate or headline-length excerpt must not disable title matching.
    body = frozenset(zip(lead, lead[1:], lead[2:])) if sum(w not in head for w in lead) >= 12 else frozenset()
    return head, body, tuple(lead) if len(lead) >= 6 else (), order


FAMILIES = {"UN Press":"UN News", "AP News":"Associated Press", "BBC":"BBC News", "Reuters World":"Reuters",
            "Reuters Business":"Reuters", "EnterpriseAM Egypt":"EnterpriseAM",
            "EnterpriseAM UAE":"EnterpriseAM", "EnterpriseAM KSA":"EnterpriseAM",
            "Al Jazeera":"Al Jazeera English", "Al Arabiya":"Al Arabiya English"}


def family(row):
    name = (row.get("reportingOrigin") or row.get("source") or "").removesuffix(" (via Google News)")
    return FAMILIES.get(name, name)


SAME_TEXT = 8       # words in the same order: a headline this long is rarely written twice
# Words that make another statement of a headline when they replace one of its words.
NAMES = re.compile(r"(?:iran|tehran|israel|saudi|riyadh|emirat|dubai|qatar|doha|kuwait|bahrain|oman|iraq|baghdad|kurd|syria|damascus|leban|beirut|jordan|amman|egypt|cairo"
                   r"|sudan|khartoum|ethiopia|libya|tripoli|tunisia|algeria|morocc|turk|ankara|yemen|palestin|houthi|america|russia|moscow|chin|india|pakistan|brit|fr[ae]nc|german"
                   r"|europe)\w*|uae|irgc|idf|hezbollah|hamas|rsf|gaza|us|un|eu|uk|nato|opec|trump|washington|eisenkot|netanyahu")
TURNS = re.compile(r"(?:not?|never|without|den(?:y|ie)|reject|refus|accept|agree|approv|oppos|halt|suspend|cancel|resum|reopen|clos|shut|open|rais|ris|rose|cut|fall|fell|gain|drop|slip"
                   r"|jump|climb|fail|releas|start|beg[iau]n|stop|end|remain|withdr[ae]w|captur|los|lost|win|won|up|down|higher|lower)(?:e|s|es|ed|d|ing|ning|ped|ping|ting|led|ling)?")
VOICE = re.compile(r"says?|said|claims?|claimed|reports?|reported|confirms?|confirmed|announces?|announced")


def changes(left, right):
    return [place for place in SequenceMatcher(None, left, right, False).get_opcodes() if place[0] != "equal"]


@lru_cache(maxsize=4096)
def says_another(left, right):
    """Whether what differs between two headlines is a name, a number, an outcome or who says it. Then they are two reports, however alike."""
    for kind, a, b, c, d in changes(left, right):
        changed = left[a:b] + right[c:d]
        named, voiced = any(map(NAMES.fullmatch, changed)), any(map(VOICE.fullmatch, changed))
        if any(w.isdigit() or TURNS.fullmatch(w) for w in changed) or named and (kind == "replace" or voiced) or voiced and min(a, c) < 4:
            return True
    return False


def reworded(left, right):
    """One agency's headline with a word or two changed, added or cut: "Israeli forces kill four in Gaza, including girl" and "Israeli forces
    kill 4 in Gaza, including girl: civil defense"."""
    if min(len(left), len(right)) < SAME_TEXT or len(places := changes(left, right)) > 2:
        return False
    same = len(left) - sum(b - a for _, a, b, _, _ in places)
    return same >= max(SAME_TEXT, .75 * max(len(left), len(right))) and not says_another(left, right)


def copied(a, b):
    """Compare comparable text. A headline alone cannot demonstrate original reporting."""
    left, first, excerpt, told = a
    right, second, other, heard = b
    shorter = min(len(excerpt), len(other)) - 1     # a feed can cut its text short, and its last word too
    if excerpt and excerpt == other or shorter >= 12 and excerpt[:shorter] == other[:shorter]:
        return True
    if first and first == second or reworded(told, heard):
        return True
    # A text that is another outlet's headline: an agency's own, under a new one.
    if reworded(told, other) or reworded(heard, excerpt):
        return True
    if first and second and len(first & second) >= .85 * min(len(first), len(second)):
        return True
    if first and second or any(x.isdigit() for x in left ^ right):
        return False
    return bool(left and right and len(left & right) >= .85 * len(left | right) and (left == right or not says_another(told, heard)))


# A report credited only to other coverage cannot independently verify it.
SECONDARY_CREDIT = re.compile(
    r"\s[-–—]\s*(?:media )?reports?\s*$|\b(?:according to|citing) (?:a |an |the )?"
    r"(?:media reports?|news reports?|report (?:by|in))\b", re.I)
WIRE_REFERENCE = re.compile(
    r"\b(?:according to|citing|told|tells?|(?:witness(?:es)?|officials?|sources?) to) (?:the )?"
    r"(Reuters|AP|AFP|Associated Press)\b|\b(Reuters|AP|AFP|Associated Press) (?:reports?|reveals?|says|reported)\b", re.I)


# "A security source told AFP" or "with an AFP journalist witnessing" stands in AFP's own text, whoever publishes it.
AGENCY_TEXT = re.compile(r"\b(?:told|tells|to|with|by) (?:the |an? )?(Reuters|AFP|Agence France-Presse|AP|Associated Press)\b(?! (?:report|investigation|poll|survey|tally))")
AGENCIES = {"AP": "Associated Press", "Agence France-Presse": "AFP"}


def agency_text(row):
    """The agency whose text an outlet carries without saying so at the top, or ""."""
    match = AGENCY_TEXT.search((row.get("summary") or "")[:600])
    return AGENCIES.get(match[1], match[1]) if match else ""


def secondary_report(row):
    title = row.get("title") or ""
    if SECONDARY_CREDIT.search(title):
        return True
    name = family(row) or row.get("origin") or row.get("publisher") or ""
    for match in WIRE_REFERENCE.finditer(title):
        agency = (match[1] or match[2]).casefold()
        if agency == "ap":
            agency = "associated press"
        if agency != name.casefold():
            return True
    return False


def independent_reports(rows):
    """One supporting report per distinct origin. Never join two wires through a host.

    Resolve the agencies first, then single-text families. A publisher carrying both Reuters
    and AP copy adds no third source, but an additional distinct report can count.
    Resolve ties consistently across timeline, evidence, ranking and alert order.
    """
    groups = defaultdict(list)
    for row in rows:
        name = not row.get("reportingOrigin") and agency_text(row) or family(row)
        if name:
            groups[name].append(row)
    if len(groups) < 2:
        return {name: group[0] for name, group in groups.items()}
    signatures = {name: {copy_signature(r) for r in group} for name, group in groups.items()}

    def priority(name):
        explicit = any(r.get("reportingOrigin") or agency_text(r) for r in groups[name])
        return not explicit, len(signatures[name]), min(str(r.get("grade") or "Z") for r in groups[name]), name.casefold(), name

    chosen, prior, speaking = {}, [], set()
    for name in sorted(groups, key=priority):
        for row in sorted(groups[name], key=lambda r: (family(r) != name, str(r.get("grade") or "Z"), r.get("url") or "", r.get("title") or "")):
            if family(row) in speaking and not row.get("reportingOrigin"):
                continue    # this newsroom already stands for the agency that it quotes: one newsroom, one count
            sig = copy_signature(row)
            if not any(copied(sig, other) for other in prior):
                chosen[name] = row
                speaking.add(family(row))
                break
        prior.extend(signatures[name])      # a copy's copies are copies too
    return {name: chosen[name] for name in groups if name in chosen}


def independent_sources(rows):
    return list(independent_reports(rows))


# What hit a ship is often known only from one side. Iran calls most Hormuz strikes mine strikes; shipping bodies and
# AFP's count of attack reports dispute it. So a mine as the cause always needs its claimant in the same sentence.
MINES = re.compile(r"\b(?:mine[- ](?:strikes?|blasts?|hits?|attacks?|incidents?|detonations?)"
                   r"|(?:hit|hits|hitting|struck|strik\w+)\s(?:\w+\s){0,3}mines?(?![- ]?(?:lay|storage|depot|stock|sweep|hunt|clear|boat|ship|vessel|warehouse|site|factor))|mines?\s(?:\w+\s){0,2}(?:hit|struck|damaged|sank))\b", re.I)
AT_SEA = re.compile(r"\b(?:tankers?|ships?|shipping|vessels?|carriers?|maritime|naval|sea|strait|hormuz|gulf)\b", re.I)
PARTY = r"(?:Iran\w*|Tehran|IRGC|Revolutionary Guard\w*(?: Corps)?|Houthis?|Israel\w*|IDF|Hezbollah|Hamas|army|military|navy|forces|officials?|ministry)"
SAYS = r"(?:says?|said|claim\w*|report(?:s|ed)|alleg\w*|announc\w*|insist\w*|accus\w*|stat(?:es|ed) that)"
ATTRIBUTED = re.compile(rf"\b{PARTY}\b[^.;]{{0,60}}\b{SAYS}\b|\b{SAYS} (?:by|to)\b|\baccording to\b"
                        r"|\b(?:claim(?:s|ed)?|alleged\w*|reportedly|unverified|unconfirmed|disputed|den(?:y|ies|ied))\b"
                        rf"|\breported (?:\w+ )?mine|:\s*(?:the )?{PARTY}\b[^:]*$|^(?:the )?{PARTY}:", re.I)


def mine_claim(title):
    """A headline that gives a mine as what hit a ship, whoever says so."""
    return bool(MINES.search(title) and AT_SEA.search(title))


def unattributed_mine(sentence):
    """True when a sentence gives a mine as what hit a ship without naming who says so."""
    return bool(MINES.search(sentence) and AT_SEA.search(sentence) and not ATTRIBUTED.search(sentence))


LIVE = re.compile(r"\blive (?:updates?|blog|briefing|coverage)\b|\blive\s*[:|]|^watch live\b|^opinion\b|\bnews roundup\b", re.I)


YEAR_REVIEW = re.compile(r"\b20\d\d:? (?:in review|year in review)\b|\byear[- ]in[- ]review\b|^(?:recap|review)(?: of)? 20\d\d\b", re.I)


def retrospective_feature(title):
    return bool(YEAR_REVIEW.search(title)) or bool(re.search(r"\b(?:theat(?:re|er)|documentary|memoir|exhibition|stage play)\b", title, re.I)
                and re.search(r"\b(?:tell(?:s|ing)? (?:(?:their|her|his) )?stor(?:y|ies)|recount\w*|recall\w*|look(?:s)? back)\b", title, re.I))


def digest_eligible(row):
    """Topical eligibility for Signal. Editorial summaries require separate approval."""
    title = row.get("title") or ""
    if row.get("undated"):   # serious, from Google News alone, and nobody confirms its date (publisher_dates.py)
        return False
    return row.get("label") != "analysis" and not LIVE.search(title) and not retrospective_feature(title)
