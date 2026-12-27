"""Read the featured release in Saudi Aramco's English news listing."""
import json
import re
from datetime import datetime
from html.parser import HTMLParser

_ORIGIN = "https://www.aramco.com"
_PATH = re.compile(r"/en/news-media/news/(20[0-9]{2})/[a-z0-9][a-z0-9-]*/?")


class _Listing(HTMLParser):
    def __init__(self):
        super().__init__()
        self.states = []
        self.reading = False

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "script" and fields.get("id") == "__JSS_STATE__":
            self.states.append("")
            self.reading = fields.get("type") == "application/json" and len(fields) == len(attrs)

    def handle_data(self, data):
        if self.reading:
            self.states[-1] += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.reading = False


def parse_aramco(body: bytes) -> list[tuple[str, str, str, str]]:
    parser = _Listing()
    parser.feed(body.decode("utf-8-sig"))
    parser.close()
    if len(parser.states) != 1 or parser.reading:
        return []
    try:
        page = json.loads(parser.states[0])["sitecore"]
        context = page["context"]
        if context["language"] != "en" or context["itemPath"] != "/news-media/news":
            return []
        # Do not promote related-article widgets or use a sitemap modification date.
        header = page["route"]["placeholders"]["page-top"][0]
        slot = header["placeholders"]["page-header-featured"][0]
        release = slot["customData"]["featuredArticle"]
        if not isinstance(release, dict) or release.get("articleType") != "News":
            return []
        title, path, stamp = release["title"], release["url"], release["publishDate"]
        teaser = release.get("teaser") or ""
        if not all(isinstance(x, str) for x in (title, path, stamp, teaser)):
            return []
        title = " ".join(title.split())
        path = path.removeprefix(_ORIGIN)
        match = _PATH.fullmatch(path)
        if not title or not match or match[1] != stamp[:4]:
            return []
        moment = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
        if moment.strftime("%Y-%m-%dT%H:%M:%SZ") != stamp or release.get("attributePublishDate") != stamp[:10]:
            return []
    except (KeyError, IndexError, TypeError, ValueError, RecursionError):
        return []
    return [(title, _ORIGIN + path, stamp, " ".join(teaser.split()))]
