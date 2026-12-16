"""Theatre taxonomy shared by the wire (fetch_feeds) and the signals feed (refresh_signals).

One list of theatre keys and patterns, one classifier. fetch_feeds re-exports these names, so
`fetch_feeds.THEATRES` and `fetch_feeds.classify_theatre` keep working. Standard library only."""
import re


def classify_scored(title, desc, rules, default):
    """Score rules with 3x weight on headline matches and 1x on description matches."""
    best, best_score = default, 0
    for name, rx in rules:
        score = 3 * len(re.findall(rx, title, re.I)) + len(re.findall(rx, desc, re.I))
        if score > best_score:
            best, best_score = name, score
    return best


THEATRES = [
    ("hormuz", r"\b(Hormuz|UKMTO|JMIC|Khasab|Fujairah|Ras Laffan|Strait of Hormuz)\b"),
    ("redsea", r"\b(Houthi\w*|Ansar Allah|Red Sea|Bab el-Mandeb|Bab al-Mandab|Yemen\w*|Sanaa|Jazan|Yanbu|Aden|Suez)\b"),
    ("opec", r"\b(OPEC\+?|Brent|oil quota|production ceiling|output cut|crude price|oil price|Aramco OSP)\b"),
    ("iran", r"\b(Iran\w*|Tehran|IRGC|Khamenei|Araghchi|Pezeshkian|Isfahan|Natanz|Fordow|nuclear)\b"),
    ("levant", r"\b(Israel\w*|Gaza|West Bank|Netanyahu|Jerusalem|IDF|Knesset|Jordan\w*|Amman|Hamas|Palestin\w*)\b"),
    ("lebanon", r"\b(Lebanon|Lebanese|Hezbollah|Beirut|UNIFIL|Litani)\b"),
    ("syria", r"\b(Syria\w*|Damascus|Aleppo|Idlib|Latakia|Golan)\b"),
    ("iraq", r"\b(Iraq\w*|Baghdad|Kurd\w*|Erbil|Basra|Kirkuk)\b"),
    ("sudan", r"\b(Sudan\w*|Khartoum|RSF|SAF|Darfur|El Fasher|Port Sudan)\b"),
    ("turkey", r"\b(Turkey|Turkish|T[uü]rkiye|Erdogan|Ankara|PKK|lira)\b"),
    ("horn", r"\b(Somalia|Somaliland|Ethiopia\w*|Eritrea\w*|Djibouti|Addis Ababa|Mogadishu)\b"),
    ("libya", r"\b(Libya\w*|Tripoli|Benghazi|Haftar|NOC)\b"),
    ("nile", r"\b(Egypt\w*|Cairo|Nile|GERD|Aswan|Egyptian pound)\b"),
    ("maghreb", r"\b(Morocco|Moroccan|Algeria\w*|Tunisia\w*|Western Sahara|Rabat|Algiers|Tunis|Sonatrach|Polisario)\b"),
    ("eastmed", r"\b(Cyprus|Eastern Mediterranean|Leviathan|Tamar|Karish|EastMed)\b"),
    # A Gulf state, institution or capital qualifies. The bare words Dubai, Abu Dhabi and Gulf do not on their own.
    ("gulf", r"\b(Saudi|Riyadh|Aramco|PIF|Tadawul|UAE|Emirat\w*|ADNOC|ADX|DFM|Mubadala|ADIA|ADQ|Qatar\w*|Doha|QIA|Kuwait\w*|Oman\w*|Muscat|Duqm|Bahrain\w*|Manama|GCC|sukuk|Gulf (?:states|Arab|Cooperation|economies|markets|stocks|bourses))\b"),
]

STATE_ANCHOR = re.compile(
    r"\b(UNRWA|UNIFIL|Iran\w*|Tehran|Hormuz|Houthi\w*|Yemen\w*|Red Sea|Bab el-Mandeb|Bab al-Mandab|Saudi\w*|UAE|Emirat\w*|Qatar\w*|Kuwait\w*|Oman\w*|Bahrain\w*|GCC|Gulf (?:states|countries|markets|stocks|bourses|banks|economies|Arab|allies|airlines|shipping|oil|exports|of Oman|of Aden)|Arabian Gulf|Persian Gulf|Egypt\w*|Suez|Israel\w*|Gaza|West Bank|Palestin\w*|Leban\w*|Hezbollah|Syria\w*|Iraq\w*|Kurd\w*|Turkey|Turkish|T[uü]rkiye|Libya\w*|Sudan\w*|Jordan\w*|Morocc\w*|Algeri\w*|Tunisi\w*|Somali\w*|Ethiopia\w*|Eritrea\w*|Djibouti|Middle East|Mideast|MENA|Arab League|OPEC|Aramco|ADNOC|QatarEnergy|PIF|Mubadala|ADIA|ADQ|QIA|ADGM|DIFC|DFSA|FSRA|CBUAE|SAMA|Hamas|IRGC|CENTCOM|UKMTO|Netanyahu|Eisenkot|Erdo[gğ]an|Araghchi|Khamenei|Pezeshkian|Sharaa|Aoun|Sisi|Haftar|Fujairah|Ras Laffan|Musandam|Jebel Ali)\b",
    re.I)
CITY_ANCHOR = re.compile(
    r"\b(Dubai|Abu Dhabi|Sharjah|Ajman|Ras Al Khaimah|Doha|Riyadh|Jeddah|Muscat|Manama|Cairo|Beirut|Baghdad|Damascus|Amman|Ankara|Istanbul|Tripoli|Khartoum|Sanaa|Aden|Erbil|Basra)\b",
    re.I)
TRANSMISSION = re.compile(
    r"\b(rate (?:hike|cut)s?|interest rates?|central bank|ECB|Fed\b|inflation|bond yields?|oil|crude|LNG|gas prices?|freight|shipping|tankers?|sanctions?|insurance premiums?|war-risk)\b",
    re.I)


def classify_theatre(title, desc):
    """Theatre from the headline first. The summary is consulted only when the headline names no theatre but
    does carry a region anchor or a market-transmission term, so a passing mention in a summary cannot move an
    unrelated story. With no match the fallback is the Gulf theatre (the front end has no generic theatre),
    or opec for an oil headline."""
    best = classify_scored(title, "", THEATRES, "")
    if not best and (STATE_ANCHOR.search(title) or CITY_ANCHOR.search(title) or TRANSMISSION.search(title)):
        best = classify_scored("", desc, THEATRES, "")
    if best:
        return best
    return "opec" if re.search(r"\b(oil|crude|LNG|OPEC\+?|Brent)\b", title, re.I) else "gulf"


def theatre_matched(title, desc=""):
    """True when a theatre rule matched the headline (or, as classify_theatre allows, the summary). False means the
    theatre is the Gulf fallback and must not count as Gulf exposure."""
    if classify_scored(title, "", THEATRES, ""):
        return True
    return bool(classify_scored("", desc, THEATRES, "")) and bool(
        STATE_ANCHOR.search(title) or CITY_ANCHOR.search(title) or TRANSMISSION.search(title))


def theatres_of(text):
    """Every theatre whose pattern matches the text, strongest first. Unlike classify_theatre there is no Gulf
    fallback: text that names no theatre returns an empty list."""
    scores = []
    for pos, (name, rx) in enumerate(THEATRES):
        hits = len(re.findall(rx, text or "", re.I))
        if hits:
            scores.append((-hits, pos, name))
    return [name for _, _, name in sorted(scores)]


THEATRE_KEYS = tuple(name for name, _ in THEATRES)
