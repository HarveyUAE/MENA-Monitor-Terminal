"""Dated English releases from Saudi NDMC and the Central Bank of Kuwait."""
import re
from datetime import datetime
from html.parser import HTMLParser

_NDMC = "https://www.ndmc.gov.sa"
_CBK = "https://www.cbk.gov.kw"
_SAUDI_PATH = re.compile(r"/en/w/-?[a-z0-9][a-z0-9.-]*/?")
_KUWAIT_PATH = re.compile(
    r"/en/cbk-news/announcements-and-press-releases/press-releases/"
    r"(20[0-9]{2})/([0-9]{2})/([0-9]{12})-[a-z0-9][a-z0-9-]*/?"
)


class _Listing(HTMLParser):
    """Bind the title, date and link to one closed card, ignoring surrounding navigation."""

    def __init__(self, kuwait):
        super().__init__()
        self.kuwait = kuwait
        self.depth = 0
        self.records = {}

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        classes = (fields.get("class") or "").split()
        if tag == "div" and ("media-body" if self.kuwait else "news-card") in classes:
            self.depth = 1
            self.parts = {}
            self.capture = None
            self.invalid = len(attrs) != len(fields)
            return
        if not self.depth:
            return
        if tag == "div":
            self.depth += 1
        if self.invalid:
            return
        if len(attrs) != len(fields) or tag in ("script", "style", "template"):
            self.invalid = True
            return
        field = None
        if self.kuwait:
            if tag == "span" and "date" in classes:
                field = "date"
            elif tag == "p" and not classes and "title" in self.parts:
                field = "summary"
            elif tag == "a" and re.fullmatch(r"news-title-[0-9]+", fields.get("id") or ""):
                field = "title"
                self.parts["url"] = fields.get("href") or ""
            elif tag == "a" and "btn-more" in classes:
                if self.parts.get("url") != fields.get("href"):
                    self.invalid = True
        elif tag == "h3" and "card-title" in classes:
            field = "title"
        elif tag == "div" and "card-tag" in classes:
            field = "date"
        elif tag == "a":
            if "url" in self.parts:
                self.invalid = True
            self.parts["url"] = fields.get("href") or ""
        if field:
            if self.capture or field in self.parts:
                self.invalid = True
                return
            self.parts[field] = []
            self.capture = (field, tag)

    def handle_data(self, data):
        if self.depth and self.capture and not self.invalid:
            self.parts[self.capture[0]].append(data)

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if self.capture and self.capture[1] == tag:
            self.capture = None
        if tag == "div":
            self.depth -= 1
            if not self.depth and not self.invalid and not self.capture:
                self.save()

    def save(self):
        def text(field):
            return " ".join("".join(self.parts.get(field, [])).split())

        title, stamp = text("title"), text("date")
        if not title:
            return
        origin = _CBK if self.kuwait else _NDMC
        path = self.parts.get("url", "").removeprefix(origin)
        if self.kuwait:
            match = _KUWAIT_PATH.fullmatch(path)
            if not match:
                return
            # The visible publication day must match both path components.
            # Do not infer publication time or an effective date from the slug.
            try:
                moment = datetime.strptime(match[3], "%Y%m%d%H%M")
            except ValueError:
                return
            if (moment.strftime("%Y%m%d%H%M") != match[3] or moment.strftime("%d.%m.%y") != stamp
                    or moment.strftime("%Y%m") != match[1] + match[2]):
                return
        else:
            if not _SAUDI_PATH.fullmatch(path) or not re.fullmatch(r"[0-9]{2}/[0-9]{2}/20[0-9]{2}", stamp):
                return
            try:
                moment = datetime.strptime(stamp, "%d/%m/%Y")
            except ValueError:
                return
        url = origin + path
        row = (title, url, moment.date().isoformat(), text("summary"))
        if self.records.setdefault(url, row) != row:
            self.records[url] = None


def _parse(body, kuwait):
    parser = _Listing(kuwait)
    parser.feed(body.decode("utf-8-sig"))
    parser.close()
    return [row for row in parser.records.values() if row is not None]


def parse_ndmc(body: bytes) -> list[tuple[str, str, str, str]]:
    return _parse(body, False)


def parse_cbk(body: bytes) -> list[tuple[str, str, str, str]]:
    return _parse(body, True)
