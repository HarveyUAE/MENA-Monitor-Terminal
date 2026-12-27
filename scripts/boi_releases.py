"""Bank of Israel English press-release cards. The path can name an event day."""
import re
from datetime import datetime
from html.parser import HTMLParser

ORIGIN = "https://www.boi.org.il"
_PATH = re.compile(r"/en/communication-and-publications/press-releases/[a-z0-9][a-z0-9-]*/?")


def _text(value):
    return " ".join(value.split())


class _Cards(HTMLParser):
    def __init__(self):
        super().__init__()
        self.records = {}
        self.anchor_depth = 0
        self.card = None

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "a":
            self.anchor_depth += 1
            self.card = None
            if self.anchor_depth != 1 or len(fields) != len(attrs):
                return
            path = (fields.get("href") or "").removeprefix(ORIGIN)
            title = _text(fields.get("title") or "")
            if title and _PATH.fullmatch(path):
                self.card = (ORIGIN + path, title)
                self.divs = []
                self.parts = {}
        elif self.card and tag == "div":
            markers = set((fields.get("class") or "").split()) & {"date", "spoiler"}
            if len(markers) > 1 or markers.intersection(self.parts):
                self.card = None
                return
            marker = next(iter(markers), None)
            self.divs.append(marker)
            if marker:
                self.parts[marker] = []

    def handle_data(self, data):
        if self.card and self.divs and self.divs[-1]:
            self.parts[self.divs[-1]].append(data)

    def handle_endtag(self, tag):
        if tag == "div" and self.card:
            if self.divs:
                self.divs.pop()
            else:
                self.card = None
        if tag != "a":
            return
        self.anchor_depth = max(0, self.anchor_depth - 1)
        card, self.card = self.card, None
        if not card or self.divs:
            return
        url, title = card
        # Check the visible headline against its link. Never pair text across cards.
        if _text("".join(self.parts.get("spoiler", []))) != title:
            return
        stamp = "".join(self.parts.get("date", [])).strip()
        if not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", stamp):
            return
        try:
            day = datetime.strptime(stamp, "%d/%m/%Y").date().isoformat()
        except ValueError:
            return
        # The listing supplies no summary. Conflicting duplicate URLs are ambiguous.
        row = (title, url, day, "")
        if self.records.setdefault(url, row) != row:
            self.records[url] = None


def parse_boi(body: bytes) -> list[tuple[str, str, str, str]]:
    parser = _Cards()
    parser.feed(body.decode("utf-8-sig"))
    parser.close()
    return [row for row in parser.records.values() if row is not None]
