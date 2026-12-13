"""Join reports to dated, sourced background. Never promote this to a current claim."""
import json
import re
from collections import defaultdict
from urllib.parse import urlsplit

from news_evidence import terms

# Require a subject specific to a chapter. A country name alone never matches.
RULES = {
    "levant": [(r"eisenkot|knesset|confidence vote|israel.s new (?:pm|government|prime minister)", "summary"),
               (r"hamas|hostages?|gaza ceasefire|october 7", "origins")],
    "hormuz": [(r"strait of hormuz|hormuz|tanker[s]?|shipping|transits?", "summary")],
    "redsea": [(r"houthis?|ansar allah", "actors"),
               (r"shipping|cargo|merchant vessels?|suez canal", "spillovers")],
    "lebanon": [(r"hezbollah|unifil|resolution 1701|southern lebanon", "actors")],
    "iran": [(r"nuclear|jcpoa|iaea|enrichment", "origins"),
             (r"hormuz|oil exports?|shipping", "spillovers"),
             (r"iran war|iran.israel|ceasefire|peace talks", "summary")],
    "sudan": [(r"rsf|saf|rapid support forces|humanitarian aid|darfur", "actors")],
    "iraq": [(r"oil|crude|revenue|federal budget|fiscal", "summary")],
    "libya": [(r"ceasefire|political deadlock|libyan elections?", "summary")],
    "nile": [(r"gerd|renaissance dam|nile dam", "summary")],
    "opec": [(r"production cuts?|output targets?|oil quotas?", "summary")],
    "syria": [(r"assad|interim government|constitutional declaration", "origins")],
    "maghreb": [(r"western sahara|polisario", "summary")],
    "eastmed": [(r"offshore gas|gas exports?|gas pipeline", "summary")],
    "horn": [(r"ankara declaration|ethiopian sea access|somaliland port", "summary")],
    "gulf": [(r"gulf (?:economies|growth|gdp)|gcc (?:economies|growth|gdp)", "summary")],
    "turkey": [(r"turkish mediation|ankara mediates|türkiye mediates", "summary")],
}


def background(feed, directory):
    if feed.get("curatedOnly") and not isinstance(feed.get("guideWithdrawals"), dict):
        return {}
    blocked = feed.get("guideWithdrawals") or {}
    groups = defaultdict(list)
    for row in feed.get("items", []):
        if row.get("sourceId") and row.get("sourceVersion") and row.get("theatre"):
            groups[row["theatre"]].append(row)
    entries, matches = {}, {}
    for code, reports in groups.items():
        if code not in RULES:
            continue
        try:
            guide = json.loads((directory / (code + ".json")).read_text(encoding="utf8"))
        except (OSError, ValueError):
            continue
        if guide.get("id") != code or guide.get("version") != 1:
            continue
        candidates = []
        for chapter in guide["chapters"]:
            if chapter["id"] == "outlook":
                continue
            for i, item in enumerate(chapter["entries"]):
                ids = item.get("sources", [])
                if not ids or set(ids).intersection(blocked.get(code, [])):
                    continue
                refs = [guide["sources"].get(k, {}) for k in ids]
                if not all(r.get("publisher") and urlsplit(r.get("url","")).scheme == "https" for r in refs):
                    continue
                card = dict(guide=code, chapter=chapter["id"], title=guide["title"],
                            reviewed=chapter["reviewed"], text=item["text"],
                            refs=[{k:r[k] for k in ("publisher","url","title")} for r in refs])
                candidates.append((code + "/" + chapter["id"] + "/" + str(i), terms(item["text"]), card))
        for row in reports:
            title = row["title"]
            if re.search(r"\blive\b|\broundup\b|and other (?:middle|mideast)", title, re.I):
                continue
            if code == "iran" and not re.search(r"\b(?:iran(?:ian)?|tehran|jcpoa|irgc)\b", title, re.I):
                continue
            chapter = next((name for pattern, name in RULES[code]
                            if re.search(r"\b(?:" + pattern + r")\b", title, re.I)), None)
            if not chapter:
                continue
            words = terms(title)
            best, chosen = 0, None
            for key, tokens, card in candidates:
                if card["chapter"] != chapter:
                    continue
                score = 1 + len(words & tokens)
                if score > best:
                    best, chosen = score, (key, card)
            if chosen:
                key, card = chosen
                entries[key] = card
                matches[row["sourceId"]] = [row["sourceVersion"], key]
    return {"entries": entries, "matches": matches}
