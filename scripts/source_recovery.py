"""Bounded, publisher-operated feeds for specific holes in the English wire.

A trigger is a failed *direct* feed. No Google dependency, transitive activation,
or transfer of the failing publisher's source identity.
"""
from collections import defaultdict
import re

TAMAZUJ = "https://www.radiotamazuj.org/en/feed"
ANADOLU = "https://www.aa.com.tr/en/rss/default?cat=africa"
AFRICANEWS = "https://www.africanews.com/feed/rss"
KHALEEJ = "https://www.khaleejtimes.com/stories.rss"
LIMIT = 4

SECTIONS = {"uae": "UAE", "business": "Business", "world": "World"}
TRIGGERS = {
    "Sudan": {"Sudan Tribune", "Radio Dabanga"},
    "Morocco": {"Morocco World News", "The North Africa Post"},
    "Algeria": {"Echorouk", "The North Africa Post"},
    "Tunisia": {"African Manager", "The North Africa Post"},
    "Libya": {"Libya Herald", "The North Africa Post"},
    "Shipping": {"Splash247", "Seatrade Maritime News", "Offshore Energy"},
    **{area: {"Khaleej Times · " + area} for area in SECTIONS.values()},
}
# Exact article shapes also exclude credentials, foreign domains and redirects
# encoded as parameters. The general Khaleej feed carries multiple sections.
ROUTES = {
    TAMAZUJ: ("Radio Tamazuj", "regional", "C3", ("Sudan",),
              r"https://www\.radiotamazuj\.org/en/news/article/[\w-]+/?"),
    ANADOLU: ("Anadolu Agency", "state", "C3", ("Sudan",),
              r"https://www\.aa\.com\.tr/en/[\w-]+/[\w-]+/\d+/?"),
    AFRICANEWS: ("Africanews", "regional", "C3",
                 ("Sudan", "Morocco", "Algeria", "Tunisia", "Libya", "Shipping"),
                 r"https://www\.africanews\.com/\d{4}/\d\d/\d\d/[\w-]+/?"),
    KHALEEJ: ("Khaleej Times", "regional", "B3", tuple(SECTIONS.values()),
              r"https://www\.khaleejtimes\.com/[\w-]+/(?:[\w-]+/)*[\w-]+/?"),
}
FEEDS = [(name, url, label, grade) for url, (name, label, grade, _, _) in ROUTES.items()]
PATTERNS = {
    "Sudan": r"Sudan(?:ese)?|Darfur|Khartoum|Kordofan|Gedaref|Gallabat|El Fasher|Rapid Support Forces",
    "Morocco": r"Morocc(?:o|an)|Rabat|Casablanca|Western Sahara",
    "Algeria": r"Algeria(?:n)?|Algiers",
    "Tunisia": r"Tunisia(?:n)?|Tunis",
    "Libya": r"Libya(?:n)?|Benghazi|Haftar",
    "Shipping": r"Hormuz|Red Sea|Suez|Bab (?:el|al)[ -]Mandeb|Gulf of (?:Aden|Oman)|Persian Gulf",
}


def trigger_name(feed):
    name, url = feed[:2]
    if name == "Khaleej Times" and url.startswith(KHALEEJ + "?section="):
        return name + " · " + SECTIONS.get(url.split("=")[-1], url.split("=")[-1])
    return name


def activation(url, failed):
    areas = [area for area in ROUTES[url][3] if TRIGGERS[area] & failed]
    if areas:
        return {"areas": areas, "triggers": sorted(set().union(*(TRIGGERS[a] & failed for a in areas)))}


def article(url, link):
    if not isinstance(link, str):
        return ""
    if url == AFRICANEWS and link.startswith("http://"):
        link = "https:" + link[5:]
    return link if re.fullmatch(ROUTES[url][4], link) else ""


def scope(url, link, title, areas):
    if url == KHALEEJ:
        section = SECTIONS.get(link.split("/")[3])
        return section if section in areas else None
    title = re.sub(r"\bSouth[\s‐‑–-]+Sudan(?:ese)?\b", "", title, flags=re.I)
    for area in areas:
        if area == "Shipping" and not re.search(
                r"\b(ship\w*|vessels?|tankers?|cargo|freight|maritime|ports?|mines?|transit)\b", title, re.I):
            continue
        if re.search(r"\b(?:" + PATTERNS[area] + r")\b", title, re.I):
            return area


def limit(byurl, current):
    """Give each currently contributing area a turn before filling by recency."""
    routes = defaultdict(list)
    for url, row in byurl.items():
        if row.get("recoveryArea"):
            routes[row["recoveryFeed"]].append(url)
    skipped = set()
    for urls in routes.values():
        if len(urls) <= LIMIT:
            continue
        urls.sort(key=lambda url: byurl[url]["t"], reverse=True)
        newest = {}
        for url in urls:
            if url in current:
                newest.setdefault(byurl[url]["recoveryArea"], url)
        priority = list(dict.fromkeys([*newest.values(), *urls]))
        skipped.update(priority[LIMIT:])
    return [row for url, row in byurl.items() if url not in skipped]
