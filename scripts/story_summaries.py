"""One readable summary for every story on the wire, written to data/summaries.json.

Why this exists: the story view used to show text only when an editor had reviewed a claim (about 20 of 580
reports) or when the strict publisher-preview rule passed (about 110). Everything else said "Headline only".
Two gaps caused most of the misses:

* Google News search rows (about a third of the wire) carry no description at all.
* Direct feeds often send a clipped teaser ("... expandin", "milit ...") or a dateline fragment ("[Beirut –").

For each story (rows sharing an eventKey) this module picks, in order:

1. ``publisher``: the cleanest description any report in the story carries in its own feed;
2. ``article``: the description the publisher puts on its article page for link previews (og:description,
   twitter:description or the meta description), or a short opening paragraph under a matching headline, fetched for a bounded number of stories per run and cached;

and leaves the story out when neither exists, so the page can say plainly that no summary is available.
``attach`` then writes one summary per event into feed.json (events[].summary) with this precedence: an
editor-reviewed claim (approvedUpdate, kind "reviewed"), the publisher's feed text, the article page description, and
the strict publisher preview (kind "preview"). data/news.json carries it, so a card needs no second request.

Every summary is attributed to its publisher and linked to the report it came from. Text is never generated or
rewritten beyond trimming a dateline, a clipped tail or markup, and it must share at least two specific terms
with the story's headline so a site-wide boilerplate description cannot pass as the story.

A headline and the text under it must describe one event. ``claims.tells`` judges that: text that restates the headline is
taken before text that only adds background, and text about another incident, another toll or a reaction is not taken at all.
"""
import html
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from claims import tells
from news_evidence import FURNITURE, LIVE, alignment_terms
from maritime_incidents import summary_matches

VERSION = 1
MAX_CHARS = 320
MIN_CHARS = 60
FETCH_LIMIT = 60           # article pages fetched per run (the wire refreshes about every 15 minutes)
FETCH_PER_HOST = 5         # at most this many pages from one site per run, so no publisher is hammered
FETCH_WORKERS = 8
FETCH_TIMEOUT = 8
FETCH_BUDGET = 90          # seconds; page reads not started by then wait for the next run
PAGE_BYTES = 3_000_000
RETRY_AFTER = timedelta(hours=12)   # a page that gave nothing is tried again after this
UA = "Mozilla/5.0 (compatible; MENA-Monitor/1.0; +https://harveyuae.github.io/MENA-Monitor-Terminal/)"
GENERIC = frozenset("""
gulf middle east war regional minister president news latest day week year report reports amid country
says said new world live update updates breaking
""".split())
# A source label that is shown next to its summary so a reader knows whose account it is.
LABEL_NOTE = {"state": "state media", "partisan": "partisan outlet"}
RANK_LABEL = {"wire": 0, "official": 0, "regional": 1, "analysis": 2, "aggregator": 3, "partisan": 4, "state": 4}
DATELINE = re.compile(
    r"^\s*\[?\s*(?:\(?[A-Z][A-Za-z.'’ -]{1,32}(?:,\s*[A-Z][A-Za-z.'’ -]{1,24})?\)?\s*(?:[–—-]|:)\s+)(?=[A-Z0-9\"“'‘(])")
AGENCY = re.compile(r"^\s*\((?:Reuters|AP|AFP|WAM|KUNA|SPA|QNA|BNA|ONA|Xinhua|Anadolu|dpa)\)\s*[-–—:]?\s*")
TAIL = re.compile(r"(?:\s*(?:\[\s*(?:…|\.\.\.)\s*\]|…|\.{3,}|\bRead (?:more|full)\b.*|\bContinue reading\b.*|"
                  r"The post .* appeared first on .*))+\s*$", re.I | re.S)
QUALIFIER = re.compile(r"\b(?:but|unless|however|according|allegedly|reportedly|except|despite|though|disputed|"
                       r"unconfirmed|instead|said|says|denied|denies|not|never|no)\b", re.I)
META = re.compile(r"<meta\b[^>]*>", re.I)
ATTR = re.compile(r"""([a-zA-Z:_-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")


def now_utc():
    return datetime.now(timezone.utc)


def iso(value):
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def plain(value):
    text = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", str(value or ""), flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return " ".join(text.replace(" ", " ").split())


DANGLING_TAIL = re.compile(
    r"\b(?:of|to|in|on|at|for|with|from|by|as|into|over|under|about|between|after|before|during|through|against|"
    r"the|a|an|and|or|but|that|which|who|whose|its|their|our|his|her)$",
    re.I)
PROMO_INTRO = re.compile(
    r"^(?:today on |welcome to |in this episode\b|here are (?:the )?(?:\w+|\d+) (?:key )?(?:issues|things|questions) to watch\b)"
    r"|\bhere are (?:six|five|four|three|\d+) key issues to watch\b",
    re.I)


def complete(text):
    """Cut a clipped description back to its last full sentence, or to its last whole word with an ellipsis."""
    clipped = bool(TAIL.search(text))
    text = TAIL.sub("", text).strip()
    ends = text.endswith((".", "!", "?", ".\"", ".”", "?\"", "?”", ".’", ".'"))
    if ends and not clipped and len(text) <= MAX_CHARS:
        return text
    window = text[:MAX_CHARS + 1]
    stops = [m.end() for m in re.finditer(r"[.!?][\"”’']?(?=\s+[A-Z“\"(]|$)", window)
             if not re.search(r"\b(?:Mr|Ms|Mrs|Dr|Prof|Gen|Maj|Col|Capt|Sen|Rep|St|Lt|No|U\.S|U\.N|[A-Z])\.$",
                              window[:m.end()])]
    stops = [end for end in stops if end >= MIN_CHARS]
    if stops:
        return window[:stops[-1]].strip()
    if len(text) <= MAX_CHARS and not clipped and re.search(r"[)\"”’'!?.]$", text):
        return text
    cut = window[:MAX_CHARS] if len(text) > MAX_CHARS else text
    # The last word of a clipped teaser is often cut mid-word ("expandin"), so drop it.
    words = cut.rsplit(" ", 1)[0] if " " in cut else cut
    words = words.rstrip(" ,;:–—-")
    while " " in words and DANGLING_TAIL.search(words):
        words = words.rsplit(" ", 1)[0].rstrip(" ,;:–—-")
    if len(text) > MAX_CHARS:
        # Our own cut must not drop a qualifier that changes the meaning of the sentence it ends.
        rest = re.split(r"(?<=[.!?])\s", text[len(words):], maxsplit=1)[0]
        if QUALIFIER.search(rest):
            return ""
    return words + "…" if len(words) >= MIN_CHARS else ""


def clean_lede(text, title=""):
    """Readable publisher text, or "" when what is left is too short, boilerplate or only the headline again."""
    text = plain(text)
    # A live-blog invitation is navigation, not a report (including bracket-closed promos).
    text = re.sub(r"^\[?\s*Follow\b[^.!?\]]{0,120}\blive[ -]?blog\b[^.!?\]]*[\].!?]+\s*", "", text, flags=re.I)
    text = re.sub(r"\s*(?:\bRead (?:more|full)\b|\bContinue reading\b|The post .* appeared first on ).*$", "", text,
                  flags=re.I | re.S).strip()
    if re.search(r"\bSubmitted by MEE staff on\b", text, re.I):
        return ""
    if not text or FURNITURE.search(text) or PROMO_INTRO.search(text) or re.search(r"[֐-ࣿ]", text):
        return ""
    text = AGENCY.sub("", text)
    text = DATELINE.sub("", text, count=1).lstrip("[ ")
    text = complete(re.sub(r"\s+([,.;:!?])(?=\s|$)", r"\1", text))
    if len(text) < MIN_CHARS:
        return ""
    if title:
        headline, body = alignment_terms(title), alignment_terms(text)
        if body <= headline or len(body - headline) < 3:
            return ""        # the headline restated
    return text


def aligned(text, title, titles=(), lead=""):
    """The text names something specific from its own report's headline, or two things from the story's."""
    if not summary_matches(title or "", text) or not summary_matches(lead, text, title or ""):
        return False
    body = alignment_terms(text)
    # A report grouped with the story can be about something else that happened in the same place, so text taken from it must
    # share two specific words with the lead headline. UKMTO reissues a notice under one number, which is proof enough.
    if lead and title and plain(lead).casefold() != plain(title).casefold() and not same_notice(lead, title):
        wanted = alignment_terms(lead) - GENERIC
        if len(wanted & body) < min(2, len(wanted)):
            return False
    if (alignment_terms(title or "") & body) - GENERIC:
        return True
    return any(len((alignment_terms(t) & body) - GENERIC) >= 2 for t in titles if t)


def verdict(lead, text, report_title):
    """claims.tells for a report in the story. UKMTO reissues a notice under one number, which counts as the same report."""
    return tells(lead, text, "" if same_notice(lead, report_title) else report_title)


def same_notice(one, other):
    from fetch_feeds import UKMTO_NOTICE
    found = [match and match.group(0).casefold() for match in map(UKMTO_NOTICE.search, (one, other))]
    return bool(found[0]) and found[0] == found[1]


def page_description(page):
    """The publisher's own link-preview description: og:description, then twitter:description, then description."""
    found = {}
    head = page.split("</head>", 1)[0] if "</head>" in page[:400_000] else page[:400_000]
    for tag in META.findall(head):
        attrs = {m[0].lower(): m[1] or m[2] or m[3] for m in ATTR.findall(tag)}
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        if key in ("og:description", "twitter:description", "description") and attrs.get("content"):
            found.setdefault(key, attrs["content"])
    for key in ("og:description", "twitter:description", "description"):
        if found.get(key):
            return plain(found[key])
    return ""


def article_excerpt(page, title):
    """Use a short, complete publisher lede only under the exact report headline."""
    body = re.sub(r"<(script|style|noscript)\b[^>]*>.*?</\1\s*>|<!--.*?-->", "", page[:1_000_000],
                  flags=re.I | re.S)
    heading = re.search(r"<h1\b[^>]*>(.*?)</h1\s*>", body, re.I | re.S)
    if not title or not heading or plain(heading[1]).casefold() != plain(title).casefold():
        return ""
    # Never search deeper into the story for a convenient matching paragraph.
    for match in re.finditer(r"<p\b[^>]*>(.*?)</p\s*>", body[heading.end():][:80_000], re.I | re.S):
        paragraph = plain(match[1])
        if len(paragraph) < MIN_CHARS:
            continue
        if len(paragraph) > MAX_CHARS or not re.search(r"""[.!?]["'”’]?$""", paragraph):
            return ""
        text = clean_lede(paragraph, title)
        overlap = (alignment_terms(text) & alignment_terms(title)) - GENERIC
        return text if len(overlap) >= 2 and not text.endswith("…") else ""
    return ""


def publisher(row):
    return re.sub(r"\s*\(via Google News\)\s*$", "", str(row.get("source") or ""), flags=re.I).strip()


def resolved_url(row, google_links):
    url = str(row.get("url") or "")
    match = re.match(r"^https://news\.google\.com/(?:rss/)?articles/([A-Za-z0-9_-]+)", url)
    if match:
        return (google_links or {}).get(match.group(1), "")
    return url


def fetchable(url):
    parts = urlsplit(url or "")
    return parts.scheme == "https" and bool(parts.hostname) and not LIVE.search(parts.path) \
        and not (parts.hostname or "").endswith("google.com")


def rank(row, lead_title):
    """Lead report first, then direct feeds over Google News, then stronger grades and newer reports."""
    grade = str(row.get("grade") or "C3")
    return (row.get("title") != lead_title,
            RANK_LABEL.get(row.get("label"), 2),
            "via Google News" in str(row.get("source") or ""),
            grade[:1] or "C", -(parse_time(row.get("t")) or datetime.min.replace(tzinfo=timezone.utc)).timestamp())


def entry(row, text, kind):
    out = {"text": text, "kind": kind, "publisher": publisher(row), "url": row["url"], "title": row.get("title", "")}
    if row.get("sourceVersion"):
        out["sourceVersion"] = row["sourceVersion"]
    if row.get("t"):
        out["t"] = row["t"]      # when the summarised report was published, so a card can say how old it is
    note = LABEL_NOTE.get(row.get("label"))
    if note:
        out["note"] = note
    return out


def stories(items, events):
    """eventKey -> (lead title, rows). The lead is the event's headline when the event is listed, else the newest."""
    groups = {}
    for row in items:
        key = row.get("eventKey") or row.get("story")
        if key and row.get("url"):
            groups.setdefault(key, []).append(row)
    titles = {event.get("key"): event.get("title") for event in events or () if event.get("key")}
    out = {}
    for key, rows in groups.items():
        lead = titles.get(key) or max(rows, key=lambda r: str(r.get("t") or "")).get("title", "")
        out[key] = (lead, [r for r in rows if not r.get("claimRole")] if key in titles else rows)
    return out


def candidates(ordered, cache, google):
    """(report, readable text, kind) for a story's reports: what each feed says first, then the article pages read earlier."""
    for row in ordered:
        if row.get("contentOnly") and not row.get("snippet"):
            continue
        text = clean_lede(row.get("snippet") or row.get("summary"), row.get("title", ""))
        if text:
            yield row, text, "publisher"
    for row in ordered:
        cached = cache.get(resolved_url(row, google))
        if cached and cached.get("title") == row.get("title", ""):
            text = clean_lede(cached.get("text"), row.get("title", ""))
            if text:
                yield row, text, "article"


def default_fetch(url):
    from safe_http import fetch_bytes
    return fetch_bytes(url, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml",
                                     "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip, deflate"},
                       timeout=FETCH_TIMEOUT, max_bytes=PAGE_BYTES).decode("utf-8", "replace")


def build(feed, previous=None, fetch=default_fetch, now=None, excluded=(), limit=FETCH_LIMIT,
          per_host=FETCH_PER_HOST, budget=FETCH_BUDGET, clock=time.monotonic, previous_feed=None):
    """Return the summaries document for this feed. ``previous`` is the last document (for the page cache)."""
    now = now or now_utc()
    excluded = set(excluded or ())
    items = [row for row in feed.get("items") or () if row.get("url") not in excluded]
    google = feed.get("googleLinks") or {}
    cache = dict(((previous or {}).get("pages") or {}) if (previous or {}).get("version") == VERSION else {})
    # Migrate legacy pages only when the preceding edition identifies the
    # same article unambiguously. The version check below still applies.
    if previous_feed and any("sourceVersion" not in page for page in cache.values()):
        prior = {}
        for old in previous_feed.get("items") or ():
            url = resolved_url(old, previous_feed.get("googleLinks") or {})
            if url in cache:
                prior[url] = None if url in prior else old
        for url, page in list(cache.items()):
            if "sourceVersion" in page:
                continue
            old = prior.get(url)
            if (old and old.get("sourceVersion") and page.get("title") == old.get("title")
                    and not old.get("correction") and not old.get("updateRemovedAt")):
                cache[url] = dict(page, sourceVersion=old["sourceVersion"])
            else:
                del cache[url]
    # The same headline and URL can carry corrected copy. A cached page is
    # valid only for the edition read, including when retrying a failed fetch.
    for row in items:
        url = resolved_url(row, google)
        if url in cache and cache[url].get("sourceVersion") != row.get("sourceVersion"):
            del cache[url]
    out, pending = {}, []
    groups = stories(items, feed.get("events"))
    listed = {e.get("key") for e in feed.get("events") or ()}
    for key, (lead_title, rows) in groups.items():
        titles = {lead_title, *(row.get("title") for row in rows)}
        ordered = sorted(rows, key=lambda row: rank(row, lead_title))
        chosen = backup = None
        for row, text, kind in candidates(ordered, cache, google):
            if not aligned(text, row.get("title", ""), titles, lead_title):
                continue
            fit = verdict(lead_title, text, row.get("title", ""))
            if fit == "yes":
                chosen = entry(row, text, kind)
                break
            if fit and not backup:
                backup = entry(row, text, kind)
        chosen = chosen or backup
        if chosen:
            out[key] = chosen
            continue
        for row in ordered:
            url = resolved_url(row, google)
            seen = cache.get(url)
            tried = parse_time((seen or {}).get("at")) if (seen or {}).get("title") == row.get("title", "") else None
            # Give listed stories another chance after a temporary publisher failure.
            retry = timedelta(hours=1) if key in listed else RETRY_AFTER
            if fetchable(url) and not (seen and tried and now - tried < retry):
                pending.append((key, row, url))
                break
    # Bounded page reads: listed stories first, newest within each group, one page per story, a few pages per site, within a time budget.
    pending.sort(key=lambda job: (job[0] in listed, str(job[1].get("t") or "")), reverse=True)
    hosts, chosen_jobs = {}, []
    for job in pending:
        host = (urlsplit(job[2]).hostname or "").lower()
        if hosts.get(host, 0) >= max(0, per_host) or len(chosen_jobs) >= max(0, limit):
            continue
        hosts[host] = hosts.get(host, 0) + 1
        chosen_jobs.append(job)
    pending = chosen_jobs
    deadline = clock() + budget

    def read(job):
        if clock() > deadline:  # not started in time: not marked as tried, so the next run reads it
            return job, None
        try:
            key, row, url = job
            page = fetch(url)
            description = page_description(page)
            title = row.get("title", "")
            cleaned = clean_lede(description, title)
            lead, members = groups[key]
            if cleaned and aligned(cleaned, title, [lead, *(m.get("title") for m in members)], lead):
                return job, description
            return job, article_excerpt(page, title)
        except Exception:      # a page that cannot be read leaves the story without a summary
            return job, ""
    if pending:
        with ThreadPoolExecutor(max_workers=FETCH_WORKERS) as pool:
            results = list(pool.map(read, pending))
        # One description shared by several different articles is the site's own blurb, not the story.
        counts = {}
        results = [(job, text) for job, text in results if text is not None]
        for _, text in results:
            if text:
                counts[text] = counts.get(text, 0) + 1
        for (key, row, url), text in results:
            text = "" if counts.get(text, 0) > 1 else text
            cache[url] = {"text": text[:1000], "at": iso(now), "title": row.get("title", "")}
            if row.get("sourceVersion"):
                cache[url]["sourceVersion"] = row["sourceVersion"]
            lead_title, rows = groups[key]
            cleaned = clean_lede(text, row.get("title", ""))
            if (cleaned and aligned(cleaned, row.get("title", ""), {lead_title, *(r.get("title") for r in rows)}, lead_title)
                    and verdict(lead_title, cleaned, row.get("title", ""))):
                out[key] = entry(row, cleaned, "article")
    live = {resolved_url(row, google) for row in items}
    return {"version": VERSION, "updated": iso(now), "stories": out,
            "pages": {url: value for url, value in sorted(cache.items()) if url in live}}


PRECEDENCE = ("reviewed", "publisher", "article", "preview")


def attach(feed, doc):
    """Write the best summary of each listed event into ``events[].summary`` and return how many events have one.
    Precedence: reviewed claim, publisher feed text, article page description, publisher preview."""
    rows = {}
    for row in feed.get("items") or ():
        if row.get("eventKey") and not row.get("claimRole"):
            rows.setdefault(row["eventKey"], []).append(row)
    stories = (doc or {}).get("stories") or {}
    previews = feed.get("publisherPreviews") or {}
    have = 0
    for event in feed.get("events") or ():
        members = sorted(rows.get(event.get("key"), []), key=lambda r: str(r.get("t") or ""), reverse=True)
        lead = event.get("title") or ""
        choice = backup = None
        for row in members:
            claim = row.get("approvedUpdate")
            if not isinstance(claim, dict) or not claim.get("text") or not summary_matches(
                    lead, str(claim["text"]), row.get("title") or ""):
                continue
            # An editor approved a reviewed claim for this headline by name. A publisher's excerpt still has to fit it.
            fit = "yes" if claim.get("kind") != "publisher-excerpt" else verdict(lead, str(claim["text"]), row.get("title") or "")
            # The card's own update line shows a reviewed claim and the lead's excerpt. Another report's excerpt goes in the summary slot.
            kind = "reviewed" if claim.get("kind") != "publisher-excerpt" or row.get("title") == lead else "publisher"
            if fit == "yes":
                choice = entry(row, str(claim["text"]), kind)
                break
            if fit and not backup:
                backup = entry(row, str(claim["text"]), kind)
        candidate = stories.get(event.get("key"))
        if candidate and not any(row.get("url") == candidate.get("url")
                                 and row.get("sourceVersion") == candidate.get("sourceVersion")
                                 and (not candidate.get("title") or row.get("title") == candidate["title"])
                                 for row in members):
            candidate = None
        if not choice and candidate and summary_matches(lead, candidate["text"], candidate.get("title") or ""):
            fit = verdict(lead, candidate["text"], candidate.get("title") or "")
            if fit == "yes" or fit and not backup:
                choice = dict(candidate)
        choice = choice or backup
        if not choice:
            for row in members:
                value = previews.get(row.get("sourceId"))
                if (isinstance(value, (list, tuple)) and len(value) >= 3 and str(value[2]).strip()
                        and summary_matches(lead, str(value[2]), row.get("title") or "")
                        and summary_matches(row.get("title") or "", str(value[2]))
                        and verdict(lead, str(value[2]), row.get("title") or "")):
                    choice = entry(row, str(value[2]).strip(), "preview")
                    break
        if choice:
            event["summary"] = choice
            have += 1
        else:
            event.pop("summary", None)
    return have


def refresh(feed, path, excluded=(), held=False, fetch=default_fetch, now=None, previous_feed=None):
    """Write summaries.json beside feed.json. With held news (curated-only mode) no summaries are published."""
    import json
    from pathlib import Path
    from atomic_io import write_json
    path = Path(path)
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = None
    if held:
        doc = {"version": VERSION, "updated": iso(now or now_utc()), "stories": {},
               "pages": (previous or {}).get("pages", {}) if (previous or {}).get("version") == VERSION else {}}
    else:
        doc = build(feed, previous, fetch=fetch, now=now, excluded=excluded, previous_feed=previous_feed)
    write_json(path, doc, separators=(",", ":"), newline=False)
    if not held:
        attach(feed, doc)
    return doc
