"""First-party releases. Keep the issuer's stated dates and measurement periods."""
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit
from xml.etree import ElementTree


LINKS = {
    "JO": ("Central Bank of Jordan", "https://www.cbj.gov.jo/Default/En"),
    "EG": ("Egyptian Ministry of Finance", "https://mof.gov.eg/en/media/press-releases"),
    "TN": ("National Institute of Statistics of Tunisia", "https://www.ins.tn/en"),
    "LB": ("Banque du Liban", "https://www.bdl.gov.lb/publications.php"),
    "MA": ("Bank Al-Maghrib", "https://www.bkam.ma/en/Monetary-policy/Strategic-framework/Monetary-policy-decisions/Press-release"),
    "DZ": ("Algerian Ministry of Energy and Renewable Energies", "https://www.energy.gov.dz/en"),
}
DOS = "https://dosweb.dos.gov.jo/"
SOURCES = {
    "jo-dos": ("JO", "Jordan Department of Statistics", DOS + "feed/", DOS, "release"),
    "jo-cbj": ("JO", *LINKS["JO"], "https://www.cbj.gov.jo/EN/newsdetails/", "release"),
    "eg-mof": ("EG", *LINKS["EG"], LINKS["EG"][1] + "/", "release"),
    "tn-ins": ("TN", *LINKS["TN"], "https://www.ins.tn/en/publication/", "release"),
    "ma-bam": ("MA", *LINKS["MA"], "https://www.bkam.ma/en/Press-releases/Bank-al-maghrib-board-meeting/", "release"),
    "dz-energy": ("DZ", *LINKS["DZ"], LINKS["DZ"][1] + "/", "release"),
}
MONTHS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()


# Keep each date and link inside a single, complete publisher card.
class Cards(HTMLParser):
    def __init__(self, key):
        super().__init__()
        self.tag = "article" if key == "eg-mof" else "div"
        self.marker = {"jo-cbj": "card-body", "tn-ins": "press", "ma-bam": "item-block-vis-desc",
                       "dz-energy": "hero-item", "eg-mof": ""}[key]
        self.depth = 0
        self.cards = []

    def handle_starttag(self, tag, attrs):
        if tag == self.tag:
            if not self.marker or self.marker in (dict(attrs).get("class") or "").split():
                self.card = []
                self.depth = 1
                return
            if self.depth:
                self.depth += 1
        if self.depth:
            self.card.append(self.get_starttag_text())

    def handle_endtag(self, tag):
        if self.depth and tag == self.tag:
            self.depth -= 1
            if not self.depth:
                self.cards.append(" ".join("".join(self.card).split()))
        if self.depth:
            self.card.append(f"</{tag}>")

    def handle_data(self, data):
        if self.depth:
            self.card.append(data.replace("<", " "))


def single(pattern, text):
    value, = re.findall(pattern, text)
    return value


def card_fields(key, card):
    summary = ""
    if key == "dz-energy":
        link, title = single(r'<h2><a href="([^"]+)">([^<]+)</a>', card)
        # The minister’s title alone contains the word “Energy”.
        if re.search(r"\b(?:receives|discusses|working visit|courtesy call|honou?rs)\b", title, re.I):
            return
        day, month, year = single(r'class="post-date"><i[^>]*></i> (\d+) (\w+) (\d{4}) </span>', card)
        date = datetime(int(year), MONTHS.index(month) + 1, int(day))
    else:
        path = single(r'<a [^>]*?href="([^"]+)"', card)
        if not re.fullmatch(r"/[A-Za-z0-9_/-]+", path):
            return
        link = "https://" + urlsplit(SOURCES[key][2]).netloc + path
        if key == "eg-mof":
            title = single(r'<h3 class="news-card-title [^>]*>([^<]+)</h3>', card)
            if re.search(r"\b(?:forum|conference|panel discussion|summit|award)\b", title, re.I):
                return
            stamp, label = single(r'<time date[Tt]ime="([0-9-]+)"[^>]*>([^<]+)</time>', card)
            date = datetime.strptime(stamp, "%Y-%m-%d")
            if date != datetime.strptime(label, "%d %B %Y"):
                return
        elif key == "jo-cbj":
            title = single(r'<p class="card-title">([^<]+)</p>', card)
            date = datetime.strptime(single(r'<p class="newsdate [^"]*">([0-9/]+) *</p>', card), "%Y/%m/%d")
        elif key == "ma-bam":
            title = single(r'<h5>([^<]+)</h5>', card)
            date = datetime.strptime(single(r'Published : ([0-9/]+)</span>', card), "%d/%m/%Y")
            title = "Monetary policy · " + title
        else:
            title = single(r'<div class="titre"><a [^>]+>([^<]+)</a>', card)
            date = datetime.strptime(single(r'<span class="date">([0-9-]+)</span>', card), "%d-%m-%Y")
            summary = single(r'<div class="body">([^<]+)</div>', card)
    if link.startswith(SOURCES[key][3]) and re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)?", link[len(SOURCES[key][3]):]):
        return title.strip(), link, date.date().isoformat(), summary.strip()


def parse(key, body):
    text = body.decode("utf-8-sig")
    rows = []
    if key == "jo-dos":
        if "<!DOCTYPE" in text:
            raise ValueError("Unexpected document type")
        for item in ElementTree.fromstring(text).findall("./channel/item"):
            try:
                title, link, pub = [(item.findtext(name) or "").strip() for name in ("title", "link", "pubDate")]
                if any(len(item.findall(name)) != 1 for name in ("title", "link", "pubDate")):
                    continue
                stamp = parsedate_to_datetime(pub)
                if stamp.tzinfo and re.fullmatch(re.escape(DOS) + r"[a-z0-9_-]+/", link):
                    rows.append((title, link, stamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), ""))
            except (AttributeError, ValueError, OverflowError):
                continue
    else:
        cards = Cards(key)
        cards.feed(text)
        cards.close()
        for card in cards.cards:
            try:
                row = card_fields(key, card)
                if row:
                    rows.append(row)
            except ValueError:
                continue
    return rows


def recent_period(date, year, month):
    elapsed = (date.year - int(year)) * 12 + date.month - month
    return 1 <= elapsed <= 4


def actionable(key, row):
    """Use domestic completed-period readings, never a board meeting or forecast."""
    title, url = row["title"], row["url"]
    date = datetime.fromisoformat(row["publishedAt"][:10])
    if key == "jo-dos":
        match = re.fullmatch(r"Unemployment Rate for the Total Population (?:Decreased|Increased) "
                             r"to \d{1,2}(?:\.\d+)?% in Q([1-4]) (\d{4})", title)
        if (match and recent_period(date, match[2], int(match[1]) * 3)
                and url == DOS + date.strftime("unemp_%m%Y/")):
            return "macro"
        match = re.fullmatch(r"Total Exports (?:Increased|Decreased) by \d{1,2}(?:\.\d+)?% "
                             r"During the First ([A-Za-z]+) Months of (\d{4})\.?", title)
        months = "Two Three Four Five Six Seven Eight Nine Ten Eleven".split()
        if (match and match[1] in months and recent_period(date, match[2], months.index(match[1]) + 2)
                and url == DOS + date.strftime("extr_%m%Y/")):
            return "macro"
    if key == "jo-cbj" and re.fullmatch(
            r"The Open Market Operations Committee decides to (?:raise|lower|reduce) interest rates "
            r"on all monetary policy instruments by [1-9]\d{0,2} basis points", title, re.I):
        if url == SOURCES[key][3] + title.replace(" ", "_"):
            return "macro"
    if key == "tn-ins":
        match = re.fullmatch(r"Gross Domestic Product \(GDP\), (first|second|third|fourth) quarter (\d{4})", title)
        if not match:
            return ""
        month = ("first second third fourth".split().index(match[1]) + 1) * 3
        slug = f"gross-domestic-product-gdp-{match[1]}-quarter-{match[2]}"
        if not recent_period(date, match[2], month) or url != SOURCES[key][3] + slug:
            return ""
        if re.fullmatch(
                r"(?:Preliminary estimates of the quarterly national accounts show that|The) Real Gross Domestic "
                r"Product GDP, seasonally adjusted, (?:increased|decreased) at an annual rate of \d{1,2}[,.]\d+% "
                rf"during the {match[1]} quarter of the year {match[2]}\.", row["summary"]):
            return "macro"
    return ""
