#!/usr/bin/env python3
"""Keep the figures that the daily brief and the Today ticker quote in step with their one source.

The brief is written once a day; the scenario odds are reviewed every few hours by a separate job, so a brief
that quoted "armed stalemate at 46 per cent" goes on saying so after the odds move to 51. The desk scenarios are
the only source of those odds: this step rewrites any percentage in today's edition that the brief tied to a
scenario case to the case's current figure, and the likelihood word that describes the case to its current band on
the scale Scenario outlook uses (BANDS, the same table as WEP in index.html).

The Hormuz tile on the Today ticker was a hand-entered figure; it now reads IMF PortWatch, the same weekly count
the brief's key numbers use.

check_staleness.py calls mismatches() and kpi_mismatches() so a divergence fails the hourly check.
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from refresh_portwatch import crossings_note, share_of_usual

DATA = Path(__file__).resolve().parents[1] / "data"
DUBAI = timezone(timedelta(hours=4))
PERCENT = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d+)?)(\s?(?:%|per\s?cent\b|percent\b))", re.I)
SENTENCE = re.compile(r"[^.!?]*(?:[.!?]+|$)")
# The site's scale (index.html WEP): the first band whose floor the probability reaches.
BANDS = [(95, "almost certain"), (80, "very likely"), (55, "likely"), (45, "roughly even chance"),
         (20, "unlikely"), (5, "very unlikely"), (1, "almost no chance")]
SKIP_KEYS = {"evidence", "scenario", "sources", "url", "urls", "src", "refs", "s", "leadRefs", "aiModel", "generatedAt", "date", "automatedNote"}
PORTWATCH_AGE = timedelta(days=21)


def band(prob):
    n = max(1, min(99, prob))
    return next(word for floor, word in BANDS if n >= floor)


def cases(scenario_rows):
    """Every case on the desk: its name, current probability and the probabilities it has held before."""
    out = []
    for row in scenario_rows or []:
        if not (isinstance(row, list) and len(row) > 1 and isinstance(row[1], dict)):
            continue
        body = row[1]
        history = [h.get("p") or {} for h in body.get("history") or [] if isinstance(h, dict)]
        for case in body.get("cases") or []:
            if isinstance(case, dict) and case.get("name") and isinstance(case.get("prob"), (int, float)):
                past = {p.get(case.get("id")) for p in history} - {None}
                out.append({"set": row[0], "case": case.get("id"), "assessedAt": body.get("assessedAt"),
                            "name": case["name"], "prob": case["prob"], "past": past | {case["prob"]},
                            "pattern": re.compile(r"\b" + re.escape(case["name"]).replace(r"\ ", r"[\s-]+")
                                                  .replace(r"\-", r"[\s-]") + r"\b", re.I)})
    return out


# Only bridge a name and figure with language describing the forecast itself.
# A historic probability can also be a perfectly valid price or transit change.
ODDS_BEFORE = re.compile(r"\s*(?:chance|probability|likelihood|odds)\s+(?:of|that)\s+(?:(?:a|an|the)\s+)?", re.I)
ODDS_AFTER = re.compile(
    r"(?:between (?:the US and Iran|Iran and the US) )?"
    r"(?:scenario )?"
    r"(?:(?:probability|odds|chance|likelihood) )?"
    r"(?:(?:is|are|has|have|stands|holds|remains|stays|persists|sits|rose to|fell to|moved to|"
    r"rises to|falls to|moves to) )?"
    r"(?:(?:at )?(?:a )?(?:almost certain(?:ly)?|(?:very )?(?:un)?likely|roughly even (?:chance|odds)(?: bet)?|"
    r"almost no chance|chance|probability|odds|likelihood) )?"
    r"(?:(?:to (?:persist|emerge)|of (?:persisting|emerging)) )?"
    r"(?:at (?:a )?|[:(] ?)?", re.I)


def _tied(sentence, known):
    """Associate only explicit forecast phrases. Skip ambiguous and cross-clause numbers."""
    named = [(match, c) for c in known for match in c["pattern"].finditer(sentence)]
    pairs = []
    for m in PERCENT.finditer(sentence):
        matches = []
        for name, case in named:
            if name.end() <= m.start():
                bridge = sentence[name.end():m.start()]
                # Allow the common parenthetical wording "crisis, at 52 per cent".
                bridge = re.sub(r",\s+(?=at\s)", " ", bridge, flags=re.I)
                bridge = " ".join(bridge.split())
                if not ODDS_AFTER.fullmatch(bridge + " " if bridge else ""):
                    continue
            elif not ODDS_BEFORE.fullmatch(sentence[m.end():name.start()]):
                continue
            matches.append(case)
        if len(matches) == 1 and float(m.group(1)) in matches[0]["past"]:
            pairs.append((matches[0], m))
    return pairs


# A likelihood word as the brief may write it, with the band it stands for. Longer phrases come first so "very
# unlikely" is never read as "unlikely", and the noun phrases keep their article.
WORD = re.compile(r"\b(?:(a)\s+)?(almost certainly|almost certain|very unlikely|very likely|unlikely|likely|"
                  r"roughly even (?:chance|odds)|almost no chance)\b", re.I)
NOUNS = {"roughly even chance", "almost no chance"}
LINKS = {"is": "has", "remains": "has", "stays": "has", "are": "have", "remain": "have", "stay": "have",
         "was": "had", "were": "had"}
LINK = re.compile(r"\b(" + "|".join(LINKS) + r")\s+$", re.I)


def canonical(word):
    word = re.sub(r"\s+", " ", word.lower())
    return {"almost certainly": "almost certain", "roughly even odds": "roughly even chance"}.get(word, word)


def _bound_words(sentence, case, m, known):
    """The likelihood words that describe this case: those between its name and its percentage, with no other
    case named in between. A word after the figure ("at 41 per cent, strikes will very likely go on") is about
    something else and is left alone."""
    names = [n for n in case["pattern"].finditer(sentence)]
    if not names:
        return []
    name = min(names, key=lambda n: abs(n.start() - m.start()))
    lo, hi = min(name.end(), m.start()), max(name.start(), m.start())
    span = sentence[lo:hi]
    if any(c is not case and c["pattern"].search(span) for c in known):
        return []
    return [(lo + w.start(), lo + w.end(), w) for w in WORD.finditer(span)]


def _reword(sentence, start, end, found, target):
    """The sentence with one likelihood word replaced by the band's word, or None when no plain rewrite keeps the
    grammar (the hourly check then reports it and the brief is written again)."""
    old = canonical(found.group(2))
    before, word = sentence[:start], None
    if old in NOUNS and target in NOUNS:
        word = ("a " if target == "roughly even chance" else "") + target
    elif old not in NOUNS and target not in NOUNS:
        if found.group(2).lower() == "almost certainly":          # used as an adverb: "will almost certainly go on"
            word = {"almost certain": "almost certainly", "very likely": "very likely", "likely": "likely"}.get(target)
        else:
            word = target
    elif old in NOUNS:                                              # "is a roughly even chance" -> "is likely"
        at = re.search(r"\bat\s+$", before, re.I)
        if at:
            before = before[:at.start()]
            word = target
        elif LINK.search(before):
            word = target
    else:                                                           # "is likely to persist" -> "has a roughly even chance to persist"
        link = LINK.search(before)
        if link:
            verb = LINKS[link.group(1).lower()]
            before = before[:link.start()] + _same_case(link.group(1), verb) + " "
            word = ("a " if target == "roughly even chance" else "") + target
    if word is None:
        return None
    return before + _same_case(found.group(0), word) + sentence[end:]


def _word_faults(sentence, known):
    """(case, start, end, match) for each likelihood word that names another band than the case's current one."""
    out = []
    for case, m in _tied(sentence, known):
        for start, end, w in _bound_words(sentence, case, m, known):
            if canonical(w.group(2)) != band(case["prob"]):
                out.append((case, start, end, w))
    return out


def _sync_text(text, known):
    changed, out = 0, []
    for sentence in SENTENCE.findall(text):
        stale = [(c, m) for c, m in _tied(sentence, known) if float(m.group(1)) != c["prob"]]
        for case, m in sorted(stale, key=lambda p: p[1].start(), reverse=True):
            sentence = sentence[:m.start()] + f"{case['prob']:g}{m.group(2)}" + sentence[m.end():]
            changed += 1
        # The likelihood word follows the case's current band, the same scale Scenario outlook shows, whether the
        # brief chose it wrongly when written or the odds have since moved.
        for case, start, end, w in sorted(_word_faults(sentence, known), key=lambda f: f[1], reverse=True):
            fixed = _reword(sentence, start, end, w, band(case["prob"]))
            if fixed is not None:
                sentence = fixed
                changed += 1
        out.append(sentence)
    return "".join(out), changed


def _same_case(original, word):
    return word[:1].upper() + word[1:] if original[:1].isupper() else word


MOVED = 5   # percentage points: the size of move the scenario log calls a change
UNCHANGED = re.compile(r"\bscenarios?\b.*\b(?:unchanged|no change|not changed|steady|the same)\b|\bunchanged\b.*\bscenarios?\b", re.I | re.S)


def _texts(value, key=None):
    if key in SKIP_KEYS:
        return
    if isinstance(value, str):
        yield value
    elif isinstance(value, (dict, list)):
        for k, v in value.items() if isinstance(value, dict) else ((key, v) for v in value):
            yield from _texts(v, k)


def sync_odds(edition, scenario_rows):
    """Rewrite scenario percentages in one brief edition to the desk's current odds. Returns the count changed."""
    known = cases(scenario_rows)
    total = 0

    def walk(value, key=None):
        nonlocal total
        if key in SKIP_KEYS:
            return value
        if isinstance(value, dict):
            return {k: walk(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [walk(v, key) for v in value]
        if isinstance(value, str) and PERCENT.search(value):
            text, n = _sync_text(value, known)
            total += n
            return text
        return value

    if not known or not isinstance(edition, dict):
        return 0
    moved = any(abs(float(m.group(1)) - case["prob"]) >= MOVED for text in _texts(edition) for sentence in SENTENCE.findall(text)
                for case, m in _tied(sentence, known))
    synced = walk(edition)
    if moved and isinstance(synced.get("change"), str):
        # "The baseline scenario remains unchanged" was true of the odds the brief was drafted with, not of these.
        synced["change"] = "".join(s for s in SENTENCE.findall(synced["change"]) if not UNCHANGED.search(s)).strip()
    # Carry case identity and vintage alongside the quote. Never infer it from a number alone.
    for judgment in synced.get("keyJudgments") or []:
        if not isinstance(judgment, dict):
            continue
        text = judgment.get("t") or ""
        matched = [c for sentence in SENTENCE.findall(text) for c, _ in _tied(sentence, known)]
        if len(matched) == 1 and matched[0]["case"] and matched[0]["assessedAt"]:
            ref = {key: matched[0][key] for key in ("set", "case", "assessedAt")}
            if judgment.get("scenario") != ref:
                judgment["scenario"] = ref
                total += 1
            if ref["set"] == "redsea" and not re.search(r"Iran(?:[’']s)? (?:base case|(?:armed )?stalemate)", text, re.I):
                judgment["t"] = "Assuming the Iran base case, " + re.sub("^There ", "there ", text)
                total += 1
    if total:
        edition.clear()
        edition.update(synced)
    return total


def mismatches(edition, scenario_rows):
    """Sentences in the edition whose scenario percentage differs from the desk's current figure."""
    known, found = cases(scenario_rows), []

    def walk(value, key=None):
        if key in SKIP_KEYS:
            return
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, k)
        elif isinstance(value, list):
            for v in value:
                walk(v, key)
        elif isinstance(value, str):
            for sentence in SENTENCE.findall(value):
                for case, m in _tied(sentence, known):
                    if float(m.group(1)) != case["prob"]:
                        found.append(f"{case['name']}: brief says {m.group(1)}%, scenarios say {case['prob']:g}%")
                for case, _, _, w in _word_faults(sentence, known):
                    found.append(f"{case['name']}: brief says \"{w.group(2)}\", scenarios say \"{band(case['prob'])}\"")

    if known and isinstance(edition, dict):
        walk(edition)
    return found


def latest_edition(desk):
    briefs = ((desk.get("cols") or {}).get("briefs") or []) if isinstance(desk, dict) else []
    rows = sorted((r for r in briefs if isinstance(r, list) and len(r) > 1 and isinstance(r[1], dict)),
                  key=lambda r: r[0], reverse=True)
    return rows[0][1] if rows else None


def parse_day(value):
    try:
        return datetime.fromisoformat(str(value)).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def hormuz_kpi(portwatch, now):
    """The Today ticker's Hormuz tile from IMF PortWatch, or None when PortWatch has no recent week."""
    if not isinstance(portwatch, dict):
        return None
    through = parse_day(portwatch.get("through"))
    if not (portwatch.get("ok") and through and timedelta(0) <= now - through <= PORTWATCH_AGE):
        return None
    row = next((r for r in portwatch.get("rows") or [] if "Hormuz" in str(r.get("name"))), None)
    if not row or not isinstance(row.get("current"), int) or not isinstance(row.get("prior"), int):
        return None
    when = f"{through.day} {through:%b}"
    share = share_of_usual(row)
    wider = crossings_note(portwatch, now)
    normal = f" and an average of {row['usual']} a week in {row['usualYear']}" if share else ""
    return {"value": str(row["current"]), "unit": " vessels/week", "label": "Hormuz transits",
            "source": "IMF PortWatch", "url": "https://portwatch.imf.org/", "asOf": through.date().isoformat(),
            "delta": f"Cargo ships and tankers, week to {when}, against {row['prior']} the week before{normal}. PortWatch counts "
                     "ships broadcasting their position, so it can miss transits made with transponders off."
                     + (f" {wider}." if wider else ""),
            "note": f"week to {when}",
            # Shown on the tile: week on week alone, a disrupted strait reads as steady. Ships that have stopped
            # broadcasting are missing from this week's count but not from the reference year, so the tile says so.
            "share": f"{share}, AIS signals only" if share else "",
            # Two weekly PortWatch points: the Today strip and the chart need a series, and the old tanker-per-day
            # history must not be drawn on the same line as an all-vessel weekly count.
            "spark": [[(through - timedelta(days=7)).date().isoformat(), row["prior"]], [through.date().isoformat(), row["current"]]]}


def sync_kpis(desk, portwatch, now):
    """Point the Today ticker's Hormuz tile at PortWatch. Returns True when it changed."""
    fresh = hormuz_kpi(portwatch, now)
    snapshot = dict((desk.get("cols") or {}).get("snapshot") or []).get("latest") if isinstance(desk, dict) else None
    if not fresh or not isinstance(snapshot, dict):
        return False
    for item in snapshot.get("kpis") or []:
        if isinstance(item, dict) and item.get("id") == "hormuz":
            before = dict(item)
            item.pop("tone", None)
            item.update(fresh)
            return item != before
    return False


def kpi_mismatches(desk, portwatch, now):
    fresh = hormuz_kpi(portwatch, now)
    snapshot = dict((desk.get("cols") or {}).get("snapshot") or []).get("latest") or {}
    item = next((k for k in snapshot.get("kpis") or [] if isinstance(k, dict) and k.get("id") == "hormuz"), None)
    if not fresh or not item:
        return []
    if item.get("value") != fresh["value"] or item.get("unit") != fresh["unit"]:
        return [f"Hormuz tile shows {item.get('value')}{item.get('unit', '')}, PortWatch has {fresh['value']}{fresh['unit']}"]
    return []


def main():
    from atomic_io import write_json
    try:
        desk = json.loads((DATA / "desk.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"Figure sync skipped: {type(error).__name__}")
        return 0
    try:
        portwatch = json.loads((DATA / "portwatch.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        portwatch = {}
    now = datetime.now(timezone.utc)
    edition = latest_edition(desk)
    scenarios = (desk.get("cols") or {}).get("scenarios")
    before = mismatches(edition, scenarios) if edition else []
    moved = sync_odds(edition, scenarios) if edition else 0
    tile = sync_kpis(desk, portwatch, now)
    if moved or tile:
        write_json(DATA / "desk.json", desk, separators=(",", ":"), newline=False)
    # The Today AI daily brief panel reads data/ai-brief.json, a second copy of the brief: keep its odds in step too.
    ai_moved = 0
    try:
        ai = json.loads((DATA / "ai-brief.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ai = None
    ai_brief = ai.get("brief") if isinstance(ai, dict) else None
    if isinstance(ai_brief, dict):
        before += [f"AI daily brief panel: {line}" for line in mismatches(ai_brief, scenarios)]
        ai_moved = sync_odds(ai_brief, scenarios)
        if ai_moved:
            write_json(DATA / "ai-brief.json", ai, indent=1)
    for line in before:
        print(f"::notice::Brief odds updated. {line}")
    if tile:
        print("::notice::Hormuz tile updated from IMF PortWatch.")
    if not (moved or tile or ai_moved):
        print("Brief odds and Hormuz tile already match their sources.")
    left = (mismatches(edition, scenarios) if edition else []) + kpi_mismatches(desk, portwatch, now)
    if isinstance(ai_brief, dict):
        left += [f"AI daily brief panel: {line}" for line in mismatches(ai_brief, scenarios)]
    for line in left:
        print(f"::warning::Figures still disagree after the update: {line}")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main())
