"""Quote the BOI's FX observation only when its headline, date, lead and body agree."""
import re
from datetime import datetime, timedelta
from html.parser import HTMLParser


class _Release(HTMLParser):
    def __init__(self):
        super().__init__()
        self.divs = []
        self.active = self.complete = False
        self.capture = None
        self.fields = {"title": [], "day": [], "lead": [], "paragraph": []}

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        if tag == "article":
            if self.active:
                raise ValueError("Nested article")
            if props.get("id") == "printArea":
                if self.complete:
                    raise ValueError("Multiple releases")
                self.active = True
        if not self.active:
            return
        # Accept only simple, unbroken text fields in the known article layout.
        self.capture = None
        parent = self.divs[-1] if self.divs else None
        field = {("articleHeader", "h2"): "title", ("detailsRight", "span"): "day",
                 ("articleBody", "p"): "paragraph"}.get((parent, tag))
        if tag == "div":
            cls = props.get("class")
            self.divs.append(cls)
            if cls == "h3" and parent == "articleHeader":
                field = "lead"
        if field:
            self.capture = tag, field, []

    def handle_data(self, data):
        if self.capture:
            self.capture[2].append(data)

    def handle_endtag(self, tag):
        if not self.active:
            return
        if self.capture:
            opening, field, parts = self.capture
            value = " ".join("".join(parts).split())
            if opening == tag and value:
                self.fields[field].append(value)
            self.capture = None
        if tag == "div":
            if not self.divs:
                raise ValueError("Unbalanced article")
            self.divs.pop()
        if tag == "article":
            self.active = False
            self.complete = not self.divs


def reserves_pattern(period):
    amount = r"\$[1-9][0-9]{0,2}(?:,[0-9]{3}){0,2} million"
    return re.compile(
        rf"Israel[’']s foreign exchange reserves at the end of {period} stood at {amount}, "
        rf"an? (?:increase|decrease) of {amount} from their level at the end of the previous month\.(?= |$)"
    )


def valid_observation(title, date, summary):
    period = (datetime.fromisoformat(date).replace(day=1) - timedelta(days=1)).strftime("%B %Y")
    return (title == f"Foreign Exchange Reserves at the Bank of Israel, {period}"
            and reserves_pattern(period).fullmatch(summary))


def extract(title: str, date: str, body: bytes) -> str:
    try:
        day = datetime.strptime(date, "%Y-%m-%d")
        period = (day.replace(day=1) - timedelta(days=1)).strftime("%B %Y")
        if title != f"Foreign Exchange Reserves at the Bank of Israel, {period}":
            return ""
        article = _Release()
        article.feed(body.decode("utf-8-sig"))
        article.close()
        fields = article.fields
        if (not article.complete or fields["title"] != [title]
                or fields["day"] != [day.strftime("%d/%m/%Y")]):
            return ""
        lead, = fields["lead"]
        observation = reserves_pattern(period)
        match = observation.match(lead)
        paragraphs = [p for p in fields["paragraph"] if observation.match(p)]
        if match and len(paragraphs) == 1 and paragraphs[0].startswith(match[0]):
            return match[0]
    except ValueError:
        pass
    return ""
