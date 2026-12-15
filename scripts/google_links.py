"""Resolve Google News redirect links to the publisher's own article address.

Many wire rows come from Google News search feeds, whose links are news.google.com/rss/articles/<id> redirects.
Readers should land on the publisher's page, so each run resolves a bounded number of new ids and keeps the
answers in feed["googleLinks"] (id -> publisher URL). The row's own url is left unchanged because the site uses
it as the story's identity (read state, claims, related coverage); the page swaps the link when it is used.

Two decodings are tried. Older ids carry the publisher URL inside their base64 payload, so they decode offline.
Newer ids (payload starting "AU_yqL") need Google's own decoding endpoint: read the article page for its
signature and timestamp, then ask the batchexecute endpoint for the URL. Any failure leaves the link as it was.
"""
import base64
import json
import re
import time
from urllib.parse import urlencode, urlsplit

from safe_http import fetch_bytes

ARTICLE = re.compile(r"^https://news\.google\.com/(?:rss/)?articles/([A-Za-z0-9_-]+)")
EMBEDDED = re.compile(rb"https?://[\x21-\x7e]+")
SIGNATURE = re.compile(r'data-n-a-sg="([^"]+)"')
TIMESTAMP = re.compile(r'data-n-a-ts="(\d+)"')
BATCH = "https://news.google.com/_/DotsSplashUi/data/batchexecute"
UA = "Mozilla/5.0 (compatible; MENA-Monitor/1.0; +https://harveyuae.github.io/MENA-Monitor-Terminal/)"


def article_id(url):
    match = ARTICLE.match(str(url or ""))
    return match.group(1) if match else ""


def publisher_url(value):
    """A resolved address is kept only if it is an http(s) page somewhere other than Google."""
    try:
        parts = urlsplit(str(value or ""))
    except ValueError:
        return ""
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not host or "." not in host:
        return ""
    if host == "google.com" or host.endswith(".google.com") or host.endswith(".googleusercontent.com"):
        return ""
    return str(value)


def decode_offline(gid):
    """Older ids embed the URL in their payload; newer ones ("AU_yqL...") do not and return ""."""
    try:
        raw = base64.urlsafe_b64decode(gid + "=" * (-len(gid) % 4))
    except (ValueError, TypeError):
        return ""
    body = raw[3:] if raw[:3] == b"\x08\x13\x22" else raw
    if b"AU_yqL" in body[:8]:
        return ""
    match = EMBEDDED.search(body)
    if not match:
        return ""
    try:
        return publisher_url(match.group(0).decode("ascii"))
    except UnicodeDecodeError:
        return ""


def decode_online(gid, fetch=fetch_bytes, timeout=10):
    page = fetch(f"https://news.google.com/rss/articles/{gid}",
                 headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}, timeout=timeout).decode("utf-8", "replace")
    sig, ts = SIGNATURE.search(page), TIMESTAMP.search(page)
    if not sig or not ts:
        return ""
    request = ('["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,null,null,null,null,null,0,1],'
               f'"X","X",1,[1,1,1],1,1,null,0,0,null,0],"{gid}",{ts.group(1)},"{sig.group(1)}"]')
    body = urlencode({"f.req": json.dumps([[["Fbv4je", request]]])}).encode()
    text = fetch(BATCH, data=body, method="POST", timeout=timeout, headers={
        "User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}).decode("utf-8", "replace")
    return parse_batch(text)


def parse_batch(text):
    """The answer is an anti-JSON prefix, a blank line, then JSON whose first row holds ["garturlres", url, ...]."""
    try:
        rows = json.loads(text.split("\n\n", 1)[1])
        for row in rows:
            if isinstance(row, list) and len(row) > 2 and row[0] == "wrb.fr" and isinstance(row[2], str):
                payload = json.loads(row[2])
                if isinstance(payload, list) and len(payload) > 1:
                    return publisher_url(payload[1])
    except (IndexError, ValueError, TypeError):
        return ""
    return ""


def rows_in(*docs):
    """Every Google News link anywhere in the given JSON documents, as {"url": ...} rows in the order found.
    The wire rows come first from the caller; this picks up the links drawn elsewhere on the site
    (background reading, story history, the desk's briefs and news, theatre levels) so they resolve too."""
    out = []

    def walk(value):
        if isinstance(value, dict):
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
        elif isinstance(value, str) and ARTICLE.match(value):
            out.append({"url": value})

    for doc in docs:
        walk(doc)
    return out


def resolve(items, known=None, fetch=fetch_bytes, budget=40, seconds=60, clock=time.monotonic, pause=0.3, sleep=time.sleep):
    """Return {id: publisher URL} for the Google rows in items: earlier answers reused, at most `budget` new
    online lookups within `seconds`. Ids no longer in items are dropped so the map stays small."""
    known = known if isinstance(known, dict) else {}
    ids = []
    for item in items:
        gid = article_id(item.get("url") if isinstance(item, dict) else "")
        if gid and gid not in ids:
            ids.append(gid)
    out, start, tries, failures = {}, clock(), 0, 0
    for gid in ids:
        url = publisher_url(known.get(gid)) or decode_offline(gid)
        if not url and tries < budget and failures < 3 and clock() - start < seconds:
            tries += 1
            try:
                url = decode_online(gid, fetch)
            except (OSError, ValueError) as error:
                url = ""
                failures += 1
                if failures == 3:
                    print(f"Google link resolution paused after repeated errors: {type(error).__name__}")
            if tries < budget and pause:
                sleep(pause)
        if url:
            out[gid] = url
    return out
