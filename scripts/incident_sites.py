"""Explicit city-level sites of armed incidents. Silence is not a match."""
from functools import lru_cache
import re

# Mirrored in wire-clusters.js and exercised against the same case table.
CITIES = (
    "port sudan|khartoum|omdurman|bahri|nyala|zalingei|geneina|el fasher|el obeid|gedaref|gallabat|"
    "kassala|wad madani|kadugli|kosti|sennar|gaza city|rafah|khan younis|deir al balah|jabalia|"
    "nablus|jenin|tulkarm|ramallah|hebron|jerusalem|tel aviv|haifa|ashkelon|beersheba|"
    "beirut|tyre|sidon|baalbek|nabatieh|damascus|aleppo|homs|hama|idlib|latakia|daraa|"
    "baghdad|erbil|basra|mosul|kirkuk|tehran|isfahan|tabriz|shiraz|bandar abbas|"
    "sanaa|aden|taiz|hodeidah|marib|saada|mukalla|riyadh|jeddah|jazan|yanbu|"
    "abu dhabi|dubai|sharjah|fujairah|doha|manama|kuwait city|muscat|amman|cairo|"
    "tripoli|benghazi|misrata|tunis|algiers|rabat|istanbul|ankara"
)
ALIASES = {
    "khartoum north": "bahri", "khartoum bahri": "bahri",
    "al fasher": "el fasher", "al fashir": "el fasher", "el fashir": "el fasher",
    "al obeid": "el obeid", "khan yunis": "khan younis", "deir el balah": "deir al balah",
    "sana'a": "sanaa", "hudaydah": "hodeidah", "hudaidah": "hodeidah",
    "taizz": "taiz", "jizan": "jazan", "esfahan": "isfahan", "arbil": "erbil",
}
CITY = re.compile(r"\b(?:" + "|".join(ALIASES) + "|" + CITIES + r")\b")
VIOLENCE = re.compile(
    r"\b(?:(?:air ?)?strikes?|struck|attacks?|attacked|raids?|raided|shelling|shelled|shells|bombs|rockets?|"
    r"bombing|bombed|missiles?|drones?|air ?raids?|gunfire|clashes|clash|battles?|fighting|explosions?|blasts?)\b")
LOCATIVE = re.compile(r"\b(?:in|near|at|outside|over|hits?|struck|targets?|targeted|attacks?|attacked|"
                      r"strikes?|shells|shelled|raids?|bombs|bombed|(?:strike|attack|raid)s? on) (?:the city of )?$")
REGION = re.compile(r"^ (?:state|province|region|governorate|district|metro|metropolitan|area|talks|summit)\b")
SPEAKER = re.compile(r"\b(?:officials?|authorities|witnesses|residents|sources?|reporters?|army|police|"
                     r"ministry|diplomats?|doctors?|military|government|correspondents?) (?:in|near|at) $")
ATTRIBUTION = re.compile(r"^ (?:says?|said|reports?|reported|confirms?|confirmed|warns?|warned|announces?|announced)\b")


@lru_cache(maxsize=8192)
def incident_site(title):
    """Ignore datelines, launch origins, destinations, speakers and mixed-site roundups."""
    text = re.split(r"[.!?](?:\s|$)", (title or "").lower().replace("u.s.", "us").replace("u.k.", "uk"), 1)[0]
    text = re.sub(r"[\s‐‑–—-]+", " ", text.replace("’", "'"))
    action = VIOLENCE.search(text)
    if not action:
        return None
    # A capital in a reporting clause is not the target. Look from the
    # first physical action onwards, e.g. "Tehran says drones hit Isfahan".
    sites = list(CITY.finditer(text, action.start()))
    if len(sites) != 1:
        return None
    city = sites[0]
    before, after = text[:city.start()], text[city.end():]
    if not LOCATIVE.search(before) or REGION.match(after):
        return None
    if SPEAKER.search(before) and ATTRIBUTION.match(after):
        return None
    return ALIASES.get(city[0], city[0])


def site_conflict(left, right):
    a, b = incident_site(left), incident_site(right)
    return bool(a and b and a != b)
