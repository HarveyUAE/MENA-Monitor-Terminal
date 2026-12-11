"""Recognise material developments and connect them to evidence readers can verify."""
import re
from collections import Counter


def pattern(expression):
    return re.compile(expression, re.I)


COMMENTARY = pattern(r"^(?:analysis|opinion|explainer|editorial|preview|profile|who|what|why|how|will|could)\b|\?\s*$")
CONDITIONAL = pattern(r"\b(?:if|could|would|may|might|expected|ahead of|set to|poised|seeks?|whether|before|not|never)\b|\?")
ROUNDUP = pattern(r"\band other (?:middle east|mideast|regional|world)\b|\bnews roundup\b")
GOVERNMENT = pattern(r"\b(?:confidence vote|vote of (?:no )?confidence|no[- ]confidence (?:motion|vote)|coalition government|minority government|new (?:\w+ ){0,2}government|government formation|incoming (?:cabinet|government)|parliamentary approval|(?:parliament|knesset) vote)\b")
GOVERNMENT_STEP = pattern(r"\b(?:votes?|voting|approv\w*|reject\w*|convenes?|debat\w*|sworn|swearing[- ]in|forms?|install\w*|toppl\w*|oust\w*|collaps\w*|confidence|replaces?|unseat\w*)\b")
GOVERNMENT_FALL = pattern(r"\b(?:no[- ]confidence|government collaps\w*|coalition collaps\w*|cabinet resign\w*|government resign\w*)\b")
GOVERNMENT_RESULT = pattern(
    r"\b(?:wins?|won|loses?|lost|passes?|passed|fails?|failed) (?:the |a |its |his |her )?(?:confidence vote|vote of (?:no )?confidence)\b|"
    r"\b(?:parliament|knesset|lawmakers) (?:approves?|approved|rejects?|rejected|backs?)\b.{0,60}\b(?:government|cabinet)\b|"
    r"\b(?:no[- ]confidence (?:motion|vote) (?:passes|fails)|sworn in as (?:prime minister|president)|government collapses|cabinet resigns)\b"
)
CONVENED = pattern(r"\b(?:convenes?|gathers?|debates?|under way|underway|begins?|polls open|opens? (?:a |the )?session)\b")
ELECTION = pattern(r"\b(?:presidential|parliamentary|national|legislative|general) elections?\b|\b(?:presidential|parliamentary) (?:vote|runoff|run-off)\b")
ELECTION_RESULT = pattern(r"\b(?:wins?|won|results? (?:announced|confirmed|certified)|declared (?:the )?winner|concedes? defeat)\b")
ELECTION_ROUND = pattern(r"\b(?:run[- ]?off|second round)\b")
RATES = pattern(r"\b(?:interest|policy|benchmark|key|base|repo|lending|deposit|overnight) rates?\b|\b\d+\s*(?:bps|basis points?)\b")
# Regional banks are often named by acronym. The Fed sets the anchor rate for the Gulf currency pegs.
FED = re.compile(r"\b(?:Federal Reserve|Fed)\b")  # case-sensitive: "fed" is also an ordinary verb
REGIONAL_BANK = pattern(r"\b(?:central bank|monetary authority|rate[- ]setting committee|CBUAE|SAMA|Saudi Central Bank|QCB|CBK|CBO|CBB|CBE|CBRT|Bank Al-Maghrib)\b")
REPO = pattern(r"\b(?:reverse )?repo (?:and reverse repo )?rates?\b")
RATE_RESULT = pattern(r"\b(?:cuts?|raises?|hikes?|holds?|keeps?|slashes?|leaves? .{0,24}unchanged|lowered|raised|held)\b")
CEASEFIRE = pattern(r"\b(?:ceasefire|cease-fire|truce)\b")
CEASEFIRE_STEP = pattern(r"\b(?:talks|mediat\w*|negotiat\w*|propos\w*|agre\w*|sign\w*|enters? into force|takes? effect|announc\w*)\b")
CEASEFIRE_RESULT = pattern(r"\b(?:(?:agrees?|agreed) (?:to|on)|signed|signs?|takes? effect|enters? into force|reached)\b")
CEASEFIRE_BREACH = pattern(r"\b(?:violat\w*|breach\w*|collaps\w*|shatter\w*)\b")


def recognise(title, title_countries, label):
    """Use actors in the headline for identity. A summary can cite several unrelated jurisdictions."""
    if not title_countries or label == "analysis" or COMMENTARY.search(title) or ROUNDUP.search(title):
        return None
    primary = title_countries[0]
    if GOVERNMENT_FALL.search(title) or GOVERNMENT_RESULT.search(title) or (GOVERNMENT.search(title) and GOVERNMENT_STEP.search(title)):
        kind = "government-fall" if GOVERNMENT_FALL.search(title) else "government-formation"
        result = GOVERNMENT_RESULT
    elif ELECTION.search(title):
        kind = "election-runoff" if ELECTION_ROUND.search(title) else "election"
        result = ELECTION_RESULT
    elif ((REGIONAL_BANK.search(title) or FED.search(title)) and RATES.search(title)) or (REPO.search(title) and RATE_RESULT.search(title)):
        kind, result = "rate-decision", RATE_RESULT
        if FED.search(title) and not REGIONAL_BANK.search(title):
            # "Egypt: Federal Reserve raises rates" is a Fed decision reported from Cairo.
            primary = "US"
    elif CEASEFIRE.search(title) and CEASEFIRE_STEP.search(title) and not CEASEFIRE_BREACH.search(title):
        # Negotiations in two theatres should never coincide just because the same mediator is named.
        primary = "+".join(sorted(set(title_countries)))
        kind, result = "ceasefire", CEASEFIRE_RESULT
    else:
        return None
    stage = "reported-result" if result.search(title) and not CONDITIONAL.search(title) else (
        "underway" if CONVENED.search(title) else "pending"
    )
    return {"type": kind, "subject": primary, "stage": stage}


STAGE_RANK = {"pending": 0, "underway": 1, "reported-result": 2}
TITLES = {
    "government-formation": "Government formation", "government-fall": "Government collapse or confidence challenge",
    "election": "National election", "election-runoff": "Election runoff",
    "rate-decision": "Monetary policy decision", "ceasefire": "Ceasefire diplomacy",
}
# Topic signals establish which consequence is worth monitoring. They carry no finding
# about whether it materialised. Each path requires a specific report about the development.
CHANNELS = {
    "gaza": (pattern(r"\bGaza\b"), pattern(r"\b(?:ceasefire|peace plan|aid|reconstruct\w*|disarm\w*|negotiat\w*|govern\w*)\b"),
             "Gaza", "Check for a published decision on talks, aid or reconstruction.",
             "A change in terms could alter implementation and the prospects for reconstruction."),
    "west-bank": (pattern(r"\b(?:West Bank|settler\w*|settlements?)\b"), pattern(r"\b(?:settler\w*|settlements?|annex\w*|violence|policy|enforcement)\b"),
                  "West Bank", "Watch for settlement approvals, enforcement orders or a cabinet directive.",
                  "Implementation could change local tensions and diplomatic responses."),
    "lebanon": (pattern(r"\b(?:Lebanon|Lebanese|Hezbollah)\b"), pattern(r"\b(?:talks|disarm\w*|ceasefire|mediat\w*|military|polic\w*)\b"),
                "Lebanon", "Watch the next official statement on talks, ceasefire terms or disarmament.",
                "A change in the talks could affect the likelihood of renewed escalation."),
    "iran": (pattern(r"\b(?:Iran\w*|Tehran)\b"), pattern(r"\b(?:nuclear|sanction\w*|diplomac\w*|talks|mediati\w*|strike\w*|threat\w*|defen[cs]e|policy)\b"),
             "Iran", "Look for a formal policy decision or a public change in diplomatic or military posture.",
             "A shift in posture could affect Gulf security and, if routes or facilities are affected, shipping and energy exposure."),
    "civilian": (pattern(r"\b(?:aid|civilian\w*|displac\w*|humanitarian)\b"), pattern(r"\b(?:access|corridor\w*|border|restric\w*|deliver\w*|crossing\w*)\b"),
                 "Humanitarian access", "Check whether agencies report a change in access or actual deliveries.",
                 "Sustained changes could affect displacement and the demand for support in neighbouring countries."),
    "shipping": (pattern(r"\b(?:Hormuz|Red Sea|Suez|Bab el.Mandeb|shipping|tanker\w*)\b"), pattern(r"\b(?:transits?|routes?|rates?|insurance|restric\w*|escort\w*|disrupt\w*|blockade)\b"),
                 "Shipping and energy", "Check official maritime notices and actual vessel movements.",
                 "Sustained rerouting or reduced passage could raise delivery times and costs."),
    "markets": (pattern(r"\b(?:rates?|yields?|currency|bonds?|inflation|debt)\b"), pattern(r"\b(?:interest|central bank|borrow\w*|inflation|currency|debt|yield\w*)\b"),
                "Rates and financing", "Compare the published decision and guidance with local yields and the currency.",
                "A sustained repricing could pass through to sovereign and corporate funding costs."),
    "external": (pattern(r"\b(?:foreign government|mediator\w*|international partners?|international lenders?|United Nations|IMF)\b"),
                 pattern(r"\b(?:recognit\w*|mediati\w*|sanction\w*|agreement\w*|funding|aid|condemn\w*)\b"),
                 "External response", "Look for an official statement, revised negotiating terms or a change to funding conditions.",
                 "A formal decision could change diplomatic support, implementation or access to funding."),
}


def coverage(profile, members, candidates):
    """Link specific related evidence and conditional consequences to the clustered development."""
    subject = set(profile["subject"].split("+"))
    member_urls = {row["url"] for row in members}
    names = Counter(entity for row in members for entity in row.get("entities", []))
    shared_names = {name for name, count in names.items() if count >= 2}
    member_tokens = Counter(token for row in members for token in row["_toks"])
    # Misspelled or uncatalogued actors can still connect reports through recurring headline tokens.
    common = {token for token, count in member_tokens.items() if count >= 2 and len(token) >= 6}
    last = max(row["_ts"] for row in members)
    related = [
        row for row in candidates
        if row["url"] not in member_urls and abs((last - row["_ts"]).total_seconds()) <= 48 * 3600
        and subject.intersection(row.get("countries", []))
        and (shared_names.intersection(row.get("entities", [])) or len(common & row["_toks"]) >= 2)
    ]
    paths = []
    for where, signal, label, watch, consequence in CHANNELS.values():
        sources = []
        for row in related + members:
            # Require both signals in the same headline or excerpt. A headline plus an
            # unrelated mention in the excerpt is too weak to support a transmission path.
            fields = [row["title"], row.get("summary") or ""]
            if any(where.search(field) and signal.search(field) for field in fields):
                sources.append(row)
        if not sources:
            continue
        evidence = min(sources, key=lambda row: (row.get("grade") or "C3", -row["_ts"].timestamp()))
        path = {"title": label, "watch": watch, "consequence": consequence,
                "source": {key: evidence[key] for key in ("title", "source", "url", "t")}}
        if label == "Iran":
            path["scenario"] = "iran"
        elif label == "Shipping and energy":
            if evidence.get("theatre") in {"redsea", "hormuz"}:
                path["scenario"] = "redsea" if evidence["theatre"] == "redsea" else "iran"
        paths.append(path)
    return paths
