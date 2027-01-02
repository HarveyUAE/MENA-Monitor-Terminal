"""Experimental early warning. No change to published odds, theatre levels or mail."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

AREAS = {
    "gulf": r"saudi|riyadh|jazan|uae|united arab emirates|dubai|abu dhabi|qatar|kuwait|bahrain|oman|الخليج|السعودية|الإمارات",
    "hormuz": r"hormuz|strait of ormuz|هرمز",
    "iran": r"iran|tehran|mashhad|isfahan|إيران|ایران|طهران|تهران|איראן",
    "iraq": r"iraq|baghdad|erbil|العراق|بغداد",
    "lebanon": r"syria|damascus|سوريا|lebanon|lebanese|beirut|hezbollah|لبنان|بيروت|לבנון",
    "levant": r"israel|gaza|jordan|west bank|tel aviv|غزة|إسرائيل|ישראל",
    "libya": r"libya|morocco|algeria|tunisia|maghreb|tripoli|benghazi|ليبيا|طرابلس",
    "nile": r"nile|somalia|eritrea|ethiopia|egypt|cairo|gerd|مصر|النيل",
    "redsea": r"red sea|suez|bab el.mandeb|yemen|houthi|aden|اليمن|البحر الأحمر|الحوثي",
    "sudan": r"sudan|khartoum|darfur|el fasher|السودان|الخرطوم",
    "turkey": r"turkey|türkiye|turkish|ankara|istanbul|تركيا",
}
# Cues are evidence for review, never proof that an attack occurred.
PATTERNS = {
    "readiness": r"(?:maximum|maximal|high|heightened|full|combat) alert|(?:moves?|sends?|mobili[sz]|mass(?:es|ing)|deploy|reinforc|amass|buildup|build-up).{0,35}(?:troops|forces|warships?|submarines?|jets|military|tanks|missiles)|(?:troops|forces|fighter jets|bombers|carriers).{0,30}(?:spotted|deploy|mobiliz|mass|gather|move|arrive)|رفع الجاهزية|استنفار|حشد عسكري|כוננות שיא|آماده باش|teyakku[z]",
    "diplomacy": r"(?:restricts? travel|evacuat|pulls?|withdraw|order|recall|leave|depart|shut|clos).{0,48}(?:staff|diplomat|embass|personnel|consulate)|(?:embass|diplomat|consulate).{0,40}(?:evacuat|withdraw|clos|depart)|(?:urge|tell|advise|order).{0,25}(?:citizens|nationals).{0,25}(?:leave|depart)|إجلاء الدبلوماسيين|سحب السفراء|تخلیه سفارت|פינוי שגרירות|büyükelçilik tahliye",
    "aviation": r"(?:rerout|clos|shut|restrict|suspend|cancel|divert|halt).{0,32}(?:airspace|flights)|(?:airspace|flights).{0,30}(?:clos|suspend|shut|halt|restrict|cancel)|إغلاق المجال الجوي|بسته شدن حریم هوایی|סגירת המרחב האווירי|hava sahası kapat",
    "maritime": r"maritime warning|naval blockade|(?:shipping|shipowners|tankers|vessels).{0,35}(?:rerout|avoid|suspend|divert)|(?:halt|suspend|block).{0,22}(?:transit|shipping)|تحذير بحري|حصار بحري",
    "decision": r"(?:green.?light|authori[sz]|approv|\borders?\b|decid|clears? the way|gives? the go.ahead|vows?|threatens?|poised|set to|prepares? to|plans? to|imminent|expected to|expects? |ready to).{0,52}(?:strike|attack|invasion|offensive|assault|invade|operation|retaliat)|(?:strike|attack|offensive).{0,24}(?:imminent|approved|authori[sz])|قرار بشن|يستعد لشن|هجوم وشيك|حمله قریب|אישור לתקיפה|saldırı emri",
    "deliberation": r"(?:weighs?|weighing|mulling|considers?|considering|discusses?).{0,35}(?:(?:air ?)?strikes?|military action|attacks?|invasion|offensive)",
    "civil": r"(?:open|ready|prepare).{0,20}(?:bomb )?shelters|evacuation orders?|orders?.{0,28}evacuat|civil defen[cs]e.{0,32}alert|فتح الملاجئ|أوامر إخلاء|פתיחת מקלטים",
    "markets": r"(?:war.risk|insurance|oil prices|brent|freight rates).{0,35}(?:surge|soar|spike|double|jump)|ارتفاع تأمين",
    "local reports": r"(?:witnesses|locals|residents|local media|sources).{0,50}(?:convoy|unusual|troop movement|military activity)|تحركات عسكرية|شهود عيان.{0,30}تحركات",
}
REASSURE = re.compile(r"nothing imminent|\bno\b.{0,28}\b(?:attacks?|strikes?|imminent|invasion)\b|no (?:new |imminent )?(?:attacks?|strikes?|plans?)|stand(?:s|ing)? down|de.escalat|talks resume|ceasefire (?:agreed|holds|in force)|truce (?:agreed|holds)|(?<!won’t )(?<!won't )rules? out|لا هجوم|نفي|وقف إطلاق النار")
SKIP = re.compile(r"\?|؟|\b(?:false|fake|den(?:y|ies|ied|ials?)|debunk|hoax|untrue|not|never|drills?|exercises?|unfounded|rejects?|disinformation|months? ago|in 20[0-9]{2}|simulat\w*|anniversary|recap|last (?:year|month|week)|years? ago|football|soccer|sports?|film|game|weather|storm|snow|hurricane|earthquake|volcano|fog|wildfire|military medical|humanitarian mission|defend|protect|maintenance|unpaid salaries|strike by (?:workers|railway|staff)|labour dispute|labor dispute)\b|لم |لا يوجد|ليس |ينفي|تدريبات|مناورات|تکذیب")
EVENT = re.compile(r"\b(?:launch|launched|launches|conducted|carried out|resumed|resumes|resume|began|begins) (?:a |an |the |new |joint |major |fresh |large.scale |military |missile |and drone |drone |wave of )*(?:air ?strikes?|attacks?|offensive|invasion)\b|\b(?:missiles?|drones?) (?:hit|struck|landed in)\b|شن غارات")
# Avoid pairing a reaction verb with the attack it describes. These reports
# remain in the primary score. Only the secondary direction check screens them.
REACTION = re.compile(
    r"\b(?:after|following|amid|in response to|in the wake of|as)\s+"
    r"(?P<context>[^,;:!?]{0,65}?\b(?:(?:air ?)?strikes?|attacks?|bombardment|bombings?|"
    r"war escalates|conflict reignites)\b)"
)
UNCERTAIN = re.compile(r"\b(?:fears?|threat\w*|warn\w*|risk\w*|possib\w*|potential|imminent|"
                       r"expected|may|could|might|will|plans?|prepar\w*|concerns?|ahead of)\b")


def forward_cues(line):
    cues = [k for k, pattern in PATTERNS.items() if re.search(pattern, line)]
    if 'decision' in cues and re.search(r'\borders? (?:an? )?(?:inquiry|probe|investigation|review)\b', line):
        cues.remove('decision')
    if 'maritime' in cues:
        segments = re.split(r'\b(?:transit|shipping)[- ](?:support|assistance|escorts?|insurance|subsidies|aid)\b', line)
        if not any(re.search(PATTERNS['maritime'], part) for part in segments):
            cues.remove('maritime')
    if not cues:
        return []
    if cues == ['aviation'] and re.search(r'\bintercept(?:s|ed)?\b.{0,40}\b(?:missiles?|drones?)\b[,:]', line):
        return []
    match = REACTION.search(line)
    if (not match or UNCERTAIN.search(match['context'])
            or any(re.search(PATTERNS[k], match['context']) for k in ('decision', 'deliberation'))):
        return cues
    # Match intent separately on either side. Never join across the removed clause.
    parts = (line[:match.start()], line[match.end():])
    separate = [fragment for part in parts for fragment in re.split(r'[,;:]|\b(?:but|and|while)\b', part)
                if re.search(r'\b(?:ahead of|in anticipation of|to prepare for|before|in preparation for)\b', fragment)]
    kept = [k for k in cues if any(re.search(PATTERNS[k], part)
                                  for part in (parts if k in ('decision', 'deliberation') else separate))]
    # A response pledge or deployment can still signal further escalation.
    for k, pattern in [('decision', r'\bvows?\b.{0,25}\b(?:revenge|response|reprisals?)\b'),
                       ('readiness', r'\b(?:deploy\w*|mobiliz\w*|mobilis\w*|reinforc\w*)\b')]:
        if k in cues and k not in kept and any(re.search(pattern, part) for part in parts):
            kept.append(k)
    return kept


RANK = ("insufficient", "watch", "high", "critical")
# Forward questions use different lookbacks and require different evidence.
WINDOWS = {"6h": 6, "24h": 24, "72h": 48, "7d": 96, "30–90d": 168}
HARD = {"readiness", "diplomacy", "aviation", "civil", "maritime"}


def stamp(value):
    if isinstance(value, str):
        try:
            t = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if t.tzinfo:
                return t.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
    return None


def norm(value):
    return re.sub(r"\W+", "", str(value or "").casefold().split(" (via ")[0])


def extract(row, at):
    if not isinstance(row, dict) or any(row.get(k) for k in ("held", "undated", "contested", "withdrawn")):
        return
    title, source = row.get("title"), row.get("source")
    if not all(isinstance(v, str) and v.strip() for v in (title, source)) or row.get("evidenceRole") == "excluded":
        return
    dates = [stamp(row[k]) for k in ("t", "publishedAt", "firstSeenAt") if k in row]
    if not (row.get("t") or row.get("publishedAt")) or any(t is None or t > at for t in dates):
        return
    age = (at - min(dates)).total_seconds() / 3600
    if age > 168:
        return
    title = " ".join(title.split())[:450]
    line = title.casefold()
    # Legislation, recollection and advocacy report a different actor or a past decision.
    if re.search(r"\b(?:moves? to (?:block|prevent|stop)|alternatives?['’”]? to|spent (?:months|weeks|years) preparing|"
                 r"decided when to|from .?nothing imminent.{0,4}to war|calls? for de.escalation)\b", line):
        return
    if "stops short of" in line or "in case of" in line or re.search(r"\bif\b", line):
        return
    if REASSURE.search(line):
        cues = ["restraint"]
    elif SKIP.search(line):
        return
    elif EVENT.search(line) and not re.search(r"\b(if|may|would|might|could|will|expected|plans?|fears?|before|to launch|to resume|prepares?|poised|ready|ordered)\b", line):
        cues = ["event"]
    else:
        cues = [k for k, pattern in PATTERNS.items() if re.search(pattern, line)]
    if "decision" in cues and re.search(r"expected to (?:stay|remain|reopen|close|shut|resume flights)", line):
        cues.remove("decision")
    if "diplomacy" in cues and "civil" in cues:
        cues.remove("civil")
    if not cues:
        return
    areas = {k for k, pattern in AREAS.items() if re.search(r"(?<!\w)(?:" + pattern + r")(?:ian|i|s|ian[a-z]*|is|ese|n|ns)?(?!\w)", line)}
    tag = row.get("theatre")
    if "event" in cues and not areas:
        return
    if not areas and isinstance(tag, str) and tag in AREAS:
        areas.add(tag)
    if not areas:
        return
    url = str(row.get("url") or "")
    try:
        parsed = urlsplit(url)
        url = url if parsed.scheme == "https" and parsed.hostname and not parsed.username else ""
    except ValueError:
        url = ""
    roots = {norm(v) for v in (source, row.get("reportingOrigin"), row.get("evidenceFamily")) if v}
    for name in ("Reuters", "Associated Press", "New York Post", "AFP", "Bloomberg"):
        if name.casefold() in line:
            roots.add(norm(name))
    ids = {"origin:" + v for v in roots} | {"text:" + norm(title)}
    if url:
        ids.add("url:" + url.split("#")[0].split("?")[0])
    eligible = (bool(url) and row.get("label") not in ("state", "opinion", "partisan") and
                row.get("evidenceRole") not in ("secondary", "shared") and
                bool(re.fullmatch("[AB][123]", str(row.get("grade", "")))))
    return dict(reviewable=bool(url) and row.get("label") not in ("state", "partisan", "opinion") and row.get("evidenceRole") != "shared", areas=areas, ids=ids, age=age, eligible=eligible, cues=cues, title=title,
                source=source[:100], url=url, t=min(dates).isoformat(), seen=max(dates).isoformat())


def components(rows):
    # Transitive overlap joins syndication chains even if the bridge arrives last.
    groups = []
    for row in rows:
        keys = row["ids"].copy()
        keep = []
        for group in groups:
            if group & keys:
                keys |= group
            else:
                keep.append(group)
        groups = keep + [keys]
    return groups


def independent(rows):
    return len(components(rows))


def adjudicate(rows, horizon):
    recent = [r for r in rows if r["age"] <= WINDOWS[horizon]]
    pro = [r for r in recent if r["cues"][0] in PATTERNS]
    contra = [r for r in recent if "restraint" in r["cues"]]
    strong = [r for r in pro if r["eligible"]]
    origins = components(strong)
    roots = len(origins)
    cues = set().union(*(r["cues"] for r in strong))
    tangible = cues & HARD
    intent = "decision" in cues
    urgent = any(r["age"] <= 3 and set(r["cues"]) & (HARD | {"decision"}) for r in strong)
    durable = len({r["t"][:10] for r in strong}) >= 2 and max((r["age"] for r in strong), default=0) - min((r["age"] for r in strong), default=0) >= 18
    challenge = []
    level = int(bool(pro))
    if roots < 2:
        challenge.append("Fewer than two qualifying source groups")
    if not tangible:
        challenge.append("No qualifying observable preparation")
    if contra:
        challenge.append("Reassurance conflicts with preparations" if tangible else "Restraint reported")
    # Require distinct origins across cue types. A single multi-cue headline
    # plus an unrelated market story must not pass this gate.
    def pair(left, right):
        if not (left & cues and right & cues):
            return False
        return any(not any(g & a["ids"] and g & b["ids"] for g in origins) and
                   any(x != y for x in left.intersection(a["cues"]) for y in right.intersection(b["cues"]))
                   for a in strong for b in strong)
    gate = roots >= 2 and tangible and pair(HARD, HARD | {"decision"})
    indirect = any("decision" in r["cues"] and r["age"] <= 3 and not r["eligible"]
                   and not any(g & r["ids"] for g in origins)
                   and r["reviewable"] for r in pro)
    review = roots >= 2 and indirect and pair({"diplomacy", "aviation", "civil"}, {"deliberation"})
    if review and not gate:
        challenge.append("Decision unconfirmed. Independent reporting on deliberation and protective action merits urgent review.")
        gate = horizon in ("6h", "24h")
    if horizon == "6h":
        gate = gate and ((urgent and intent) or review)
    elif horizon == "72h":
        gate = gate and (intent or len(tangible) >= 3)
    elif horizon in ("7d", "30–90d"):
        gate = gate and durable and (horizon == "7d" or (intent and len(tangible) >= 2))
        if not durable:
            challenge.append("Persistence not established")
    if gate:
        level = 2
        if roots >= 3 and pair(HARD, {"decision"}) and len(tangible) >= 2 and intent and urgent and horizon in ("6h", "24h"):
            level = 3
    return dict(level=RANK[level], groups=roots, preparation=sorted(cues),
                restraint=len(contra), challenge=challenge)


# A separate 12-hour evidence screen. Neither a forecast horizon nor a vote
# in adjudicate(). Never pair headlines solely because their desk tags agree.
PLACES = {
    'gulf': ['saudi arabia|saudi|riyadh|jazan|السعودية', 'uae|united arab emirates|dubai|abu dhabi|الإمارات',
             'kuwait|الكويت', 'qatar|قطر', 'bahrain|البحرين', 'oman|عمان'],
    'hormuz': ['hormuz|strait of ormuz|هرمز'],
    'iran': ['iran|tehran|mashhad|isfahan|إيران|ایران|طهران|تهران'],
    'iraq': ['iraq|baghdad|erbil|العراق|بغداد'],
    'lebanon': ['lebanon|beirut|لبنان|بيروت', 'syria|damascus|سوريا'],
    'levant': ['israel|tel aviv|إسرائيل|ישראל', 'gaza|غزة', 'west bank', 'jordan|الأردن'],
    'libya': ['libya|tripoli|benghazi|ليبيا', 'morocco', 'algeria', 'tunisia'],
    'nile': ['egypt|cairo|مصر', 'ethiopia', 'somalia', 'eritrea', 'nile|النيل'],
    'redsea': ['red sea|البحر الأحمر', 'yemen|aden|اليمن', 'suez', 'bab el.mandeb'],
    'sudan': ['sudan|khartoum|darfur|el fasher|السودان|الخرطوم'],
    'turkey': ['turkey|türkiye|ankara|istanbul|تركيا'],
}
PLACE_MATCH = [(desk, name.split('|')[0], re.compile(r'(?<!\w)(?:' + name + r')(?!\w)'))
               for desk, names in PLACES.items() for name in names]
# Deliberation can make a concrete action worth reviewing earlier. It cannot
# confirm the action, and two deliberations can never qualify together.
ACTIONS = {
    'staff withdrawal': r'\b(?:withdraws?|withdrew|withdrawn|pulls? out|pulled out|evacuates?|evacuated)\b.{0,32}\b(?:diplomats?|staff|personnel|embassy)\b|\b(?:staff|diplomats?)\b.{0,25}\b(?:pulled out|evacuated|withdrawn)\b|إجلاء الدبلوماسيين|تخلیه سفارت',
    'military deployment': r'\b(?:deploys?|deployed|moves?|moved|sends?|sent|mobilises?|mobilizes?)\b.{0,32}\b(?:troops|forces|tanks|missiles|warships|jets)\b|\b(?:troops|tanks|forces)\b.{0,20}\b(?:deployed|mobilized|mobilised|massing)\b|حشد عسكري',
    'airspace closure': r'\b(?:closes?|closed|shuts?|restricts?)\b.{0,20}\bairspace\b|\bairspace (?:is )?(?:closed|shut|restricted)\b|إغلاق المجال الجوي|بسته شدن حریم هوایی',
    'shelters opened': r'\bopens? (?:bomb )?shelters\b|فتح الملاجئ',
    'shipping diversion': r'\b(?:vessels|tankers|shipowners|shipping)\b.{0,20}\b(?:reroute|divert|avoid)\b|\b(?:suspends?|halts?) (?:all )?(?:shipping|transit)\b(?![- ](?:support|aid|assistance|escort|insurance))',
}
EXCLUDE_PREP = re.compile(
    r"\b(?:no|without|denied|denies|refutes?|rumou?rs?|reportedly|would|may|might|could|will|should|"
    r"proposes?|urges?|plans?|considering|expected|scheduled|possible|simulated|exercise|routine|"
    r"previously|earlier|last year|last month|last week|yesterday|ago|historic|anniversary|after|following|"
    r"reopens?|resumes?|reverses?|lifts?|ends?|cancels?|amid fighting|amid attacks|in response to|"
    r"refuses?|rejects?|opposes?|against|avoids?|averts?|prevents?|rules? out|technical|fault|repairs?|"
    r"calls? (?:for|to)|prepar(?:e[sd]?|ing) to|ready to|set to|told to|sought to|asked to|delays?|"
    r"weighs?|hesitates?|mulls?|considers?|considered|discusses?|as missiles strike|amid (?:ongoing )?(?:strikes|war)|"
    r"parades?|holidays?|annual|rotation|rumors?|false|civilian drill|training|rescue|aid mission|peacekeeping|floods?|hurricane|protests?|pandemic)\b"
    r"|لا |لم |نفي|ينفي|مناورات|تدريبات|تکذیب|نیست|לא |(?:[a-z]+n['’]t)\b"
)
DEBATE = re.compile(r'\b(?:weighs?|weighing|mulling|considers?|considering|authori[sz]es?|approves?|orders?)\b.{0,35}\b(?:air ?strikes?|strikes?|attacks?|invasion|military action)\b')
ACTORS = {
    'iraq': r'\b(?:iraq|iraqi army)\b', 'lebanon': r'\b(?:lebanon|lebanese army)\b',
    'syria': r'\b(?:syria|syrian army)\b', 'libya': r'\blibya\b', 'lna': r'\blna\b',
    'sudan': r'\b(?:sudan|sudanese army|saf)\b', 'rsf': r'\b(?:rsf|rapid support forces)\b',
    'yemen': r'\b(?:yemen|yemeni government)\b', 'houthis': r'\bhouthis?\b',
    'saudi': r'\bsaudi(?: arabia)?\b', 'uae': r'\b(?:uae|emirati|united arab emirates)\b',
    'qatar': r'\bqatar\b', 'oman': r'\boman\b', 'kuwait': r'\bkuwait\b', 'bahrain': r'\bbahrain\b',
    'jordan': r'\bjordan\b', 'ethiopia': r'\bethiopia\b', 'somalia': r'\bsomalia\b',
    'morocco': r'\bmorocco\b', 'algeria': r'\balgeria\b', 'tunisia': r'\btunisia\b',
    'uk': r'\b(?:u\.?k|britain|british|united kingdom)\b',
    'us': r'\b(?:u\.?s\.?a?|united states|american|pentagon)\b',
    'france': r'\b(?:france|french)\b', 'germany': r'\b(?:germany|german)\b',
    'israel': r'\b(?:idf|israeli|israel)\b', 'iran': r'\b(?:irgc|iranian|iran)\b',
    'turkey': r'\b(?:turkey|turkish|türkiye)\b', 'egypt': r'\b(?:egypt|egyptian)\b',
}


def preparation_row(raw, row):
    if row['age'] > 12 or not row['url'] or not raw.get('firstSeenAt') or raw.get('correction'):
        return
    line = row['title'].casefold()
    places = [(k, name) for k, name, pattern in PLACE_MATCH if pattern.search(line)]
    if len(places) != 1:
        return
    desk, place = places[0]
    if desk not in row['areas']:
        return
    # Identify the subject only before the verb. A location after the verb
    # does not establish who took the action.
    action = None
    subject = None
    allowed = set(row['cues']) & set(forward_cues(line))
    if allowed & HARD and not EXCLUDE_PREP.search(line) and not EVENT.search(line):
        for name, pattern in ACTIONS.items():
            match = re.search(pattern, line)
            if match:
                action = name
                prefix = line[:match.start()]
                actors = [k for k, p in ACTORS.items() if re.search(p, prefix)]
                if re.search(r'\b(?:in|near|from|outside|at)\s+\w+\s*$', prefix):
                    actors = []
                subject = actors[0] if len(actors) == 1 else None
                break
    if not action and allowed & {'decision', 'deliberation'} and DEBATE.search(line) and not re.search(
            r'\b(?:victims?|survivors?|timeline|chronology|oral history|last night|20\d\d|suspects?|detained|arrests?|trial|charges?|union|wages?|airline|pilots?|pay|workers?|staff strike|labor|labour|industrial|protest|'
            r'prevent|avert|avoid|stop|block|condemn|oppos\w*|investigat\w*|halt|cancel\w*|reject\w*|'
            r'probe|inquiry|review|ceasefire|reversal|denial|exercise|training|simulation|drill|'
            r'prices?|denies|denied|no|after|following|oil|market|stock|podcast)\b', line):
        action = 'strike discussion'
    if not action:
        return
    assets = set()
    if action == 'military deployment':
        if re.search(r'\b(?:from|leaving|back home|out of|away from|returning|withdrawal)\b', line):
            return
        assets = set(re.findall(r'\b(?:troops|forces|tanks|missiles|warships|jets)\b', line))
        if not assets:
            subject = None
    origin = norm(raw.get('reportingOrigin'))
    ids = row['ids'].copy()
    normalized = re.sub(r'^(?:(?:breaking(?: news)?|live|exclusive|update(?: \d+)?|just in)\b[\s:|–—-]*)+', '', line)
    ids.add('text:' + norm(normalized))
    if origin in {'fcdo', 'foreignoffice', 'ukforeignoffice', 'britishforeignoffice',
                  'foreigncommonwealthdevelopmentoffice', 'foreigncommonwealthanddevelopmentoffice'}:
        ids.add('authority:fcdo')
    host = urlsplit(row['url']).hostname.lower().rstrip('.')
    if host != 'news.google.com':
        parts = host.split('.')
        ids.add('host:' + '.'.join(parts[-3:] if parts[-2:-1] in (['co'], ['com'], ['org']) else parts[-2:]))
    for wire, aliases in [('ap', r'\b(?:associated press|ap)\b'), ('reuters', r'\breuters\b'),
                          ('afp', r'\b(?:afp|agence france.presse)\b'), ('bloomberg', r'\bbloomberg\b')]:
        if re.search(aliases, ' '.join([line, row['source'].lower(), str(raw.get('reportingOrigin', '')).lower()])):
            ids.add('wire:' + wire)
    # One official announcement relayed by several outlets remains one claim.
    quoted = re.search(r'\b(?:says?|said|announces?|announced|confirms?|confirmed|statement|spokesman|spokesperson|according to|officials?|ministry|press release|fcdo|foreign office|government announcement)\b', line)
    if quoted:
        ids.add('statement:' + place + ':' + action)
    attributed = bool(isinstance(raw.get('reportingOrigin'), str) and origin and origin not in {'unknown', 'staff', 'agencies', 'other'} and not quoted)
    # Preserve the actual named locality for same-action matching.
    locations = {m.group() for k, n, pattern in PLACE_MATCH if k == desk and n == place
                 for m in pattern.finditer(line)}
    return dict(row, desk=desk, place=place, locations=locations, action=action, actor=subject, ids=ids,
                assets=assets, attributed=attributed, origin=(raw.get('reportingOrigin') or '')[:100] if isinstance(raw.get('reportingOrigin'), str) else '')


def preparations(rows, check_dependency=True):
    """Return one strongest pair. The time is bounded by observed evidence,
    never backdated to an inferred incident or used as a delivery timestamp."""
    best, chosen = 'insufficient', []
    order = ['insufficient', 'single', 'convergence', 'multiple', 'corroborated']
    for place in sorted({r['place'] for r in rows}):
        local = [r for r in rows if r['place'] == place]
        groups = components(local)
        usable = sorted([r for r in local if r['eligible']], key=lambda r: (r['seen'], r['url']))
        for a in usable:
            if a['action'] == 'strike discussion':
                continue
            if not chosen:
                best, chosen = 'single', [a]
            group = next(g for g in groups if g & a['ids'])
            for b in usable:
                if group & b['ids']:
                    continue
                if b['action'] == 'strike discussion':
                    state = 'convergence'
                elif a['action'] != b['action']:
                    state = 'multiple'
                elif (a['locations'] == b['locations'] and a['actor'] and a['actor'] == b['actor'] and a['attributed'] and b['attributed']
                      and a['assets'] == b['assets'] and a['origin'] != b['origin']):
                    state = 'corroborated'
                else:
                    continue
                if order.index(state) > order.index(best):
                    best, chosen = state, [a, b]
    sensitive = []
    if check_dependency and len(chosen) == 2:
        same_place = [r for r in rows if r['place'] == chosen[0]['place']]
        for r in chosen:
            group = next(g for g in components(same_place) if g & r['ids'])
            reduced = [other for other in same_place if other['ids'].isdisjoint(group)]
            without = preparations(reduced, check_dependency=False)
            if order.index(without['state']) < order.index(best):
                sensitive.append(r['source'])
    return dict(state=best, place=chosen[0]['place'] if chosen else None, sensitiveTo=sensitive,
                actor=chosen[0]['actor'] if best == 'corroborated' else None,
                evidence=[{k: r[k] for k in ('action', 'title', 'source', 'url', 'seen', 'origin')} for r in chosen])


def assess(items, now):
    at = stamp(now)
    if at is None or not isinstance(items, list):
        raise ValueError("Need a dated snapshot and item list")
    pairs = [(x, r) for x in items if (r := extract(x, at))]
    leads = [p for x, r in pairs if (p := preparation_row(x, r))]
    rows = sorted((r for x, r in pairs),
                  key=lambda r: (r["age"], r["source"], r["title"], r["url"]))
    out = {}
    for key in AREAS:
        local = [r for r in rows if key in r["areas"]]
        events = [r for r in local if "event" in r["cues"] and r["eligible"] and r["age"] <= 6]
        horizons = {h: adjudicate(local, h) for h in WINDOWS}
        for h, view in horizons.items():
            view["review"] = challenge(local, h, view)
        refs = []
        for cue in [*PATTERNS, "restraint", "event"]:
            choices = [r for r in local if cue in r["cues"]]
            for row in sorted(choices, key=lambda r: not r["eligible"])[:2]:
                if row not in refs:
                    refs.append(row)
        out[key] = dict(active=independent(events) >= 2, horizons=horizons,
                        preparations=preparations([p for p in leads if p["desk"] == key]),
                        evidence=[{k: v for k, v in row.items() if k not in ("ids", "areas", "age")} for row in refs])
    return out


def challenge(local, horizon, initial):
    """Separate countercase and sensitivity checks. Neither edits the submitted level."""
    window = [r for r in local if r["age"] <= WINDOWS[horizon]]
    contrary = [r for r in window if "restraint" in r["cues"]]
    signals = [r for r in window if r["eligible"] and HARD.intersection(r["cues"])]
    # Knock out an entire origin (including syndicated copies) at a time.
    fragile = []
    if RANK.index(initial["level"]) >= 2:
        for row in window:
            if row["cues"][0] not in PATTERNS:
                continue
            related = next(g for g in components(window) if g & row["ids"])
            sub = [x for x in window if related.isdisjoint(x["ids"])]
            if RANK.index(adjudicate(sub, horizon)["level"]) < 2:
                fragile.append(row["source"])
    alternative = []
    removed = set()
    for row in window:
        if row["cues"][0] not in PATTERNS:
            alternative.append(row)
            continue
        screened = forward_cues(row["title"].casefold())
        kept = [c for c in row["cues"] if c in screened]
        removed.update(set(row["cues"]) - set(kept))
        if kept:
            alternative.append(dict(row, cues=kept))
    check = adjudicate(alternative, horizon)
    return {
        "direction": dict(level=check["level"], groups=check["groups"],
                          removed=sorted(removed), remaining=check["preparation"]),
        "escalation": sorted({c for r in window for c in r["cues"] if c in PATTERNS}),
        "restraintGroups": independent(contrary),
        "conflict": bool(contrary and signals),
        "sensitiveTo": sorted(set(fragile)),
        "strictLevel": adjudicate([r for r in window if r["eligible"]], horizon)["level"],
    }


def snapshot(feed, now, previous=None, campaign=None):
    clock = stamp(now)
    last = stamp(feed.get("lastSuccessfulCheck"))
    checked = stamp(feed.get("checkedAt"))
    coverage = feed.get("coverage") or {}
    fresh = (clock and last and checked and last <= checked <= clock and
             (clock - last).total_seconds() <= 3600 and coverage.get("state") == "fresh" and
             not any(coverage.get(k) for k in ("servedStale", "providerDegraded")) and
             not feed.get("curatedOnly") and isinstance(feed.get("items"), list))
    if not fresh:
        return {"version": 1, "status": "unavailable", "theatres": {}}
    result = assess(feed["items"], now)
    old = previous or {}
    prior = stamp(old.get("at"))
    if prior and prior > clock:
        raise ValueError("Snapshot regression")
    comparable = (prior and (clock - prior).total_seconds() <= 3600 and
                  old.get("version") == 1 and old.get("status") in ("partial", "fresh"))
    series = []
    for k, rec in result.items():
        campaign_time = stamp((campaign or {}).get("checkedAt"))
        if (campaign_time and checked <= campaign_time <= clock and campaign.get("active") is True
                and k in (campaign.get("theatres") or [])):
            rec["active"] = True
            rec["campaign"] = True
        past = old.get("theatres", {}).get(k, {}) if comparable else {}
        for h, view in rec["horizons"].items():
            before = past.get("horizons", {}).get(h, {}).get("level")
            view["previous"] = before
            view["change"] = ("unknown" if before not in RANK or "insufficient" in (before, view["level"])
                              else "rising" if RANK.index(before) < RANK.index(view["level"])
                              else "falling" if RANK.index(before) > RANK.index(view["level"]) else "steady")
        series.append("".join(str(RANK.index(v["level"])) for v in rec["horizons"].values()))
    # Compact append-only observations during the rolling review period. Git keeps older files.
    history = [x for x in old.get("history", []) if old.get("version") == 1 and
               isinstance(x, list) and len(x) == 2 and stamp(x[0]) and stamp(x[0]) < clock][-959:]
    history.append([now, series])
    return dict(version=1, status="partial" if coverage.get("partialSources") else "fresh",
                at=now, checked=feed["checkedAt"], last=feed["lastSuccessfulCheck"],
                order=list(AREAS), windows=list(WINDOWS), theatres=result, history=history)


def main():
    from atomic_io import write_json
    from fetch_feeds import held_news_urls, news_url_allowed, contested_urls, moderation_url
    path = Path(__file__).resolve().parents[1] / "data"
    target = path / "early-warning.json"
    try:
        feed = json.loads((path / "feed.json").read_text())
        holds = held_news_urls()
        disputed = contested_urls(feed)
        feed["items"] = [r for r in feed["items"] if r.get("url") and
                         news_url_allowed(r, holds) and moderation_url(r["url"]) not in disputed]
        old = json.loads(target.read_text()) if target.exists() else {}
        campaign = json.loads((path / "escalation.json").read_text()) if (path / "escalation.json").exists() else {}
        out = snapshot(feed, datetime.now(timezone.utc).isoformat(), old, campaign)
        write_json(target, out)
        if not out["theatres"]:
            print("::warning::Early warning unavailable. No current assessment.")
    except Exception:
        write_json(target, {"version": 1, "status": "unavailable", "theatres": {}})
        raise


if __name__ == "__main__":
    main()
