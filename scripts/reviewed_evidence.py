"""Validate explicit desk decisions and bind them to the exact wire item they reviewed."""
import json
import re
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

POLICY = Path(__file__).resolve().parents[1] / "data" / "evidence-reviews.json"
STATUSES = {"reported", "official-statement", "disputed"}
STAGES = {"report", "claim", "record", "proposed", "vote", "enacted", "implemented"}


def https(value):
    try:
        url = urlsplit(value)
        return url.scheme == "https" and url.hostname and not url.username and not url.password
    except (TypeError, ValueError):
        return False


def load_reviews(path=POLICY):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    if data.get("version") != 1 or not isinstance(data.get("reviews"), list):
        raise ValueError("Unsupported evidence review registry")
    return data["reviews"]


def select_reviews(reviews, now, allowed, parse_time):
    """An invalid or expired decision leaves only the ordinary wire evidence path."""
    accepted, blocked = {}, set()
    for review in reviews:
        if not isinstance(review, dict):
            continue
        anchor = review.get("anchor") or {}
        if not isinstance(anchor, dict) or not https(anchor.get("url")):
            continue
        url = anchor["url"]
        if review.get("decision") == "withhold":
            blocked.add(url)
            continue
        approved = parse_time(review.get("reviewedAt"))
        expiry = parse_time(review.get("expiresAt"))
        if review.get("decision") != "approve" or not approved or not expiry or not approved <= now < expiry:
            continue
        if expiry - approved > timedelta(days=7):
            continue
        text, sources = review.get("text"), review.get("sources")
        version = anchor.get("contentVersion", anchor.get("version"))
        if (not isinstance(text, str) or not 25 <= len(text.strip()) <= 300
                or review.get("status") not in STATUSES or review.get("stage") not in STAGES
                or not isinstance(sources, list) or not 1 <= len(sources) <= 4
                or not isinstance(review.get("id"), str) or not review["id"]
                or not isinstance(review.get("scope"), str) or not review["scope"].strip()
                or not isinstance(version, str) or not re.fullmatch(r"[0-9a-f]{64}", version)):
            continue
        if not all(isinstance(source, dict) and https(source.get("url")) and allowed(source)
                   and isinstance(source.get("publisher"), str) and source["publisher"].strip()
                   and isinstance(source.get("title"), str) and source["title"].strip()
                   and source.get("language") in {"en", "ar", "fa", "he", "tr", "fr"}
                   and source.get("access") in {"public-record", "public-report", "licensed"} for source in sources):
            blocked.add(url)
            continue
        titles = anchor.get("leadTitles")
        if (not isinstance(titles, list) or not 1 <= len(titles) <= 4
                or not all(isinstance(title, str) and 1 <= len(title.strip()) <= 400 for title in titles)):
            continue
        if any(source["language"] != "en" for source in sources):
            translation = review.get("translation")
            if not isinstance(translation, dict) or translation.get("decision") != "checked":
                continue
            if set(translation.get("checks", ())) != {"actor", "number", "unit", "negation", "modality", "attribution"}:
                continue
        if url in accepted:
            blocked.add(url)
        accepted[url] = review
    return {url: review for url, review in accepted.items() if url not in blocked}, blocked
