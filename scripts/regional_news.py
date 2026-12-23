"""A small, separate reading list of original-language reporting. No event inference."""
import html
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, timezone
from urllib.parse import urlsplit

# Fixed URLs only. The RSS host can differ from the approved article host.
FEEDS = (
    ("Al Jazeera", "https://www.aljazeera.net/aljazeerarss/781c419b-7a4a-4283-b898-4e3c1aed5576/"
                   "4e78ddff-0b8e-4c29-a4ab-75e1b8e4c26f", "ar", "www.aljazeera.net"),
    ("Al Modon", "https://www.almodon.com/rss", "ar", "www.almodon.com"),
    ("BBC Arabic", "https://feeds.bbci.co.uk/arabic/rss.xml", "ar", "www.bbc.com"),
    ("France 24", "https://www.france24.com/fr/moyen-orient/rss", "fr", "www.france24.com"),
    ("Le Monde", "https://www.lemonde.fr/proche-orient/rss_full.xml", "fr", "www.lemonde.fr"),
    ("RFI", "https://www.rfi.fr/fr/afrique/rss", "fr", "www.rfi.fr"),
    ("BBC Persian", "https://feeds.bbci.co.uk/persian/rss.xml", "fa", "www.bbc.com"),
    ("Iran International", "https://www.iranintl.com/fa/feed", "fa", "www.iranintl.com"),
    ("Mehr", "https://www.mehrnews.com/rss", "fa", "www.mehrnews.com"),
    ("Anadolu", "https://www.aa.com.tr/tr/rss/default?cat=dunya", "tr", "www.aa.com.tr"),
    ("TRT Haber", "https://www.trthaber.com/dunya_articles.rss", "tr", "www.trthaber.com"),
    ("BBC Türkçe", "https://feeds.bbci.co.uk/turkce/rss.xml", "tr", "www.bbc.com"),
)
CAP = 4
FOLD_TABLE = str.maketrans("ىیکı", "ييكi", "ـ")
BIDI = re.compile(r"[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def fold(s):
    """Search only. Keep the publisher's diacritics and Persian joiners for display."""
    s = unicodedata.normalize("NFKD", s.casefold())
    s = s.translate(FOLD_TABLE)
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


# One explicit geographic mention for the reader's optional English search.
PLACES = {
    "Hormuz": "هرمز|hormuz|ormuz|hurmuz", "Red Sea": "البحر الاحمر|درياي سرخ|mer rouge|kizildeniz",
    "Suez": "السويس|سوئز|suez|suveys", "Gaza": "غزة|غزه|gaza|gazze",
    "Lebanon": "لبنان|بيروت|liban|lubnan|beyrouth|beyrut", "Syria": "سوريا|سوريه|دمشق|syrie|suriye|damas",
    "Iraq": "العراق|عراق|بغداد|البصرة|irak|bagdad|basra", "Iran": "ايران|طهران|تهران|iran|teheran|tahran",
    "Israel": "اسراييل|تل ابيب|تل آويو|تل‌آويو|israel|israil|tel aviv",
    "Palestine": "فلسطين|الضفة الغربية|کرانه باختري|palestine|cisjordanie|filistin|bati seria",
    "Yemen": "اليمن|يمن|صنعاء|yemen", "Sudan": "السودان|سودان|الخرطوم|soudan|sudan|khartoum",
    "Turkey": "تركيا|تركيه|انقرة|انکارا|turquie|turkiye|ankara", "Jordan": "الاردن|اردن|jordanie|urdun",
    "Saudi Arabia": "السعودية|سعودي|عربستان|الرياض|رياض|arabie saoudite|riyad|suudi arabistan",
    "UAE": "الامارات|امارات|دبي|ابوظبي|ابو ظبي|emirats|emirats arabes unis|bae|dubai|abou dhabi",
    "Qatar": "قطر|الدوحة|qatar|katar", "Kuwait": "الكويت|کويت|koweit|kuveyt",
    "Bahrain": "البحرين|بحرين|bahrein|bahreyn", "Oman": "سلطنة عمان|مسقط|oman|umman",
    "Egypt": "مصر|القاهرة|قاهره|egypte|misir", "Libya": "ليبيا|ليبي|libye|libya",
    "Tunisia": "تونس|tunisie|tunus", "Algeria": "الجزائر|الجزاير|algerie|cezayir",
    "Morocco": "المغرب|مراکش|maroc|fas",
}
LOCATION = [(label, re.compile(r"(?<!\w)(?:[وفبل]{1,2}(?=[ء-ي]))?(?:" + fold(names) + r")(?!\w)"))
            for label, names in PLACES.items()]
TOPIC_PATTERNS = {
    "ar": (r"حرب|اشتباك|هجوم|هجمات|عسكر|جيش|سلاح|غارة|غارات|استهداف|قصف|ضرب[ةا]|قتلي|قتيل|ضحايا|قتال|"
           r"انفجار|صاروخ|صواريخ|مسير[ةا]|هدنة|وقف (?:اطلاق )?النار|امن|نزوح|مجاعة|مساعدات|عقوب|نفط|غاز|"
           r"طاقة|شحن|اقتصاد|فائدة|تضخم|تجارة|ميزاني|اسعار|خارجية|وزير|حكومة|وقف اطلاق|رئيس|انتخاب|"
           r"دبلوماس|مفاوض|اتفاق|سلام|حدود"),
    "fa": (r"جنگ|حمل[ها]|تهاجم|نظامي|ارتش|انفجار|موشک|پهپاد|کشته|امنيت|سپاه|اتش.بس|تحريم|نفت|گاز|کشتي|"
           r"انرژي|تورم|اقتصاد|بازرگان|تجارت|دولت|وزير|رييس|اعتراض|انتخاب|ديپلمات|مذاکر|توافق|صلح|مرز"),
    "fr": (r"guerre|frapp|missile|drone|attaque|militaire|\barme|explosion|\btue|combat|soldat|defense|"
           r"securite|otage|treve|cessez|famine|humanitaire|sanction|petrole|\bgaz\b|energie|navire|"
           r"blocus|economie|inflation|commerce|ministre|president|gouvernement|election|diplomat|"
           r"ambassade|negoci|accord|paix|visite|frontiere"),
    "tr": (r"savas|\bordu|asker|saldiri|olduruldu|patlama|fuze|\biha\b|ateskes|guvenlik|abluka|kitlik|"
           r"insani yardim|yaptirim|petrol|\bgaz\b|enerji|gemi|ticaret|ekonomi|enflasyon|bakan|hukumet|"
           r"secim|diplomat|yasasi|muzakere|anlasma|baris|sinir"),
}
TOPICS = {lang: re.compile(fold(pattern)) for lang, pattern in TOPIC_PATTERNS.items()}
SPORT = re.compile(fold(r"رياضة|كرة |مونديال|كاس العالم|فوتبال|ورزش|تيم ملي|football|\bsport|stade|futbol|takim|super lig"))


def pick_place(title, lang):
    text = fold(title)
    if lang in ("ar", "fa") and not re.search("[ء-ي]", text):
        return None
    if SPORT.search(text) or not TOPICS[lang].search(text):
        return None
    return next((name for name, pattern in LOCATION if pattern.search(text)), None)


PLACE_THEATRE = {
    "Hormuz": "hormuz", "Red Sea": "redsea", "Suez": "redsea", "Gaza": "gaza",
    "Lebanon": "lebanon", "Syria": "syria", "Iraq": "iraq", "Iran": "iran",
    "Israel": "israel", "Palestine": "gaza", "Yemen": "redsea", "Sudan": "sudan",
    "Turkey": "turkey", "Jordan": "jordan", "Saudi Arabia": "gulf", "UAE": "gulf",
    "Qatar": "gulf", "Kuwait": "gulf", "Bahrain": "gulf", "Oman": "gulf",
    "Egypt": "egypt", "Libya": "libya", "Tunisia": "maghreb", "Algeria": "maghreb",
    "Morocco": "maghreb",
}


def theatre_for_place(place):
    return PLACE_THEATRE.get(place or "", "")


def attach_to_events(events, regional_doc, limit=3):
    """Attach up to `limit` matching-theatre original-language links to each event for reading only.
    Never modifies evidence counts or corroboration."""
    items = (regional_doc or {}).get("items") or []
    by_theatre = {}
    for row in items:
        th = row.get("theatre") or theatre_for_place(row.get("place"))
        if th:
            by_theatre.setdefault(th, []).append(row)
    for event in events or ():
        th = event.get("theatre") or ""
        matches = by_theatre.get(th) or []
        if not matches:
            event.pop("regionalLinks", None)
            continue
        event["regionalLinks"] = [
            {k: r[k] for k in ("title", "url", "source", "lang", "t", "place") if r.get(k)}
            for r in matches[:limit]
        ]
    return events


def collect(now, get, to_utc, canonical_url, blocked=()):
    now = now.astimezone(timezone.utc)
    excluded = {canonical_url(url) for url in blocked}

    def read(feed):
        try:
            _, rows, error = get(feed)
            return rows if not error else None
        except Exception:
            return None

    health, candidates = [], []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for (source, _, lang, host), rows in zip(FEEDS, pool.map(read, FEEDS)):
            check = dict(source=source, lang=lang, status="failed" if rows is None else "quiet", count=0)
            health.append(check)
            for raw in rows or []:
                title = " ".join(BIDI.sub("", html.unescape(raw.get("title") or "")).split())
                if not 12 <= len(title) <= 280 or "<" in title or ">" in title:
                    continue
                place = pick_place(title, lang)
                if not place:
                    continue
                url = canonical_url(raw.get("link"))
                if not url or url in excluded or len(url) > 1400 or "\\" in url:
                    continue
                parsed = urlsplit(url)
                if parsed.scheme != "https" or parsed.netloc != host or parsed.path in ("", "/"):
                    continue
                try:
                    published = to_utc(raw.get("date"))
                except (OverflowError, ValueError):
                    continue
                if not published or not now - timedelta(hours=24) <= published <= now:
                    continue
                row = dict(title=title, url=url, t=published.strftime("%Y-%m-%dT%H:%M:%SZ"),
                           source=source, lang=lang, place=place, theatre=theatre_for_place(place))
                candidates.append((row, check))

    urls, titles, items = set(), set(), []
    for row, check in sorted(candidates, key=lambda pair: pair[0]["t"], reverse=True):
        key = re.sub(r"[\W_]+", "", fold(row["title"]))
        if row["url"] in urls or key in titles or check["count"] >= CAP:
            continue
        titles.add(key)
        urls.add(row["url"])
        items.append(row)
        check["count"] += 1
        check["status"] = "ok"
    return {"items": items, "health": health}
