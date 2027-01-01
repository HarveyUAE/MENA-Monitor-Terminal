"""What two AI readers settled, and how the collector applies it. docs/SETTLING.md describes the method.

settle_stories.py and settle_severity.py ask the readers and write the two files. Without them, or without an answer, the rules stand.
"""
import json
from functools import lru_cache
from pathlib import Path

from atomic_io import write_text

DATA = Path(__file__).resolve().parents[1] / "data"
MATCHES, SEVERITY, CHECKS = DATA / "story-matches.json", DATA / "story-severity.json", DATA / "accuracy.json"
SOURCES = DATA / "story-sources.json"
REPORTS, REVIEW = DATA / "story-relevance.json", DATA / "filter-review.json"
# The rows of the severity table (docs/ACCURACY-CHECK.md), as the readers see them, each with its level.
LEVELS = {"routine": 1, "words": 2, "business": 2, "comment": 2, "accident": 2, "step": 3, "disaster": 3, "violence": 3, "violence_10": 4,
          "violence_50": 5, "key_target": 4, "grave_step": 4, "critical": 5}


def matches(path=MATCHES):
    """{"<report>-<report>": {"verdict": "same", "different" or "open", "p": ...}}"""
    return _load(path, lambda key, row: key.count("-") == 1 and row["verdict"] in ("same", "different", "open") and type(row["p"]) in (int, float)
                 and isinstance(row.get("leaves", ""), str))


def kinds(path=SEVERITY):
    """{"<report>": {"first": a row of the table, "second": another or none}}"""
    return _load(path, lambda key, row: row["first"] in LEVELS and row.get("second") in (None, *LEVELS))


def sources(path=SOURCES):
    """{"<leading report>-<report>": {"p": ..., "verdict": "tells", "other" or "open"}}"""
    return _load(path, lambda key, row: key.count("-") == 1 and row["verdict"] in ("tells", "other", "open"))


def reports(path=REPORTS):
    """{"<title key>": {"p": ..., "second": ..., "verdict": "keep" or "open"}} for reports that the news filter dropped"""
    return _load(path, lambda key, row: row["verdict"] in ("keep", "open"))


def filter_open(path=REVIEW):
    """Whether the review of the news filter trial (filter_review.py) lets the readers bring reports back. Until it says yes, no."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))["on"] is True
    except (OSError, ValueError, KeyError, TypeError):
        return False


@lru_cache(maxsize=1)
def brought_back():
    """The title keys of dropped reports that both readers want on the wire. Read once in a run."""
    return frozenset(key for key, row in reports().items() if row["verdict"] == "keep") if filter_open() else frozenset()


def in_use(what, path=CHECKS):
    """Whether the weekly check (self_check.py) still finds the readers' "matches" or "severity" worth applying. Until a check says no, yes."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))["checks"][0]["use"][what] is not False
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return True


def _load(path, sound):
    """A file that is missing or damaged holds no answers, and so the rules decide. A damaged row is left out: it must not stop the news."""
    try:
        rows = json.loads(Path(path).read_text(encoding="utf-8"))["answers"].items()
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return {}
    found = {}
    for key, row in rows:
        try:
            if isinstance(row.get("at", ""), str) and sound(key, row):
                found[key] = row
        except (KeyError, AttributeError, TypeError):
            continue
    return found


def save(path, about, answers):
    """One answer to a line, so that a run changes only its own lines."""
    lines = ",\n".join(f"  {json.dumps(key)}: {json.dumps(row, sort_keys=True)}" for key, row in sorted(answers.items()))
    write_text(path, f'{{\n "version": 1,\n "about": {json.dumps(about)},\n "answers": {{\n{lines}\n }}\n}}\n')


def stories(grouped, names, answers, apart=lambda left, right: False):
    """The rules' stories (lists of report numbers) with the answers about matches applied. ``names`` holds each report's name in the answers,
    as ``matches`` returns them. Two stories with reports that the readers tell apart do not join, and neither do two that the rules know to
    be apart."""
    where = {}
    for n, name in enumerate(names):
        where.setdefault(name, n)
    same, different, leaves = [], set(), set()
    for key, answer in answers.items():
        a, b = (where.get(name) for name in key.split("-"))
        if a is None or b is None or a == b:
            continue
        if answer["verdict"] == "same":
            same.append((-answer["p"], min(a, b), max(a, b)))
        elif answer["verdict"] == "different":
            different.add(frozenset((a, b)))
            if answer.get("leaves") in (names[a], names[b]):
                leaves.add((a, b) if answer["leaves"] == names[a] else (b, a))
    grouped = [list(story) for story in grouped]
    at = {n: k for k, story in enumerate(grouped) for n in story}
    for n, other in sorted(leaves):
        if at[n] == at[other]:
            grouped[at[n]].remove(n)
            at[n] = len(grouped)
            grouped.append([n])
    for _, a, b in sorted(same):        # the surest first
        left, right = at[a], at[b]
        if left == right or apart(grouped[left], grouped[right]) or any(frozenset((i, j)) in different for i in grouped[left] for j in grouped[right]):
            continue
        for n in grouped[right]:
            at[n] = left
        grouped[left], grouped[right] = grouped[left] + grouped[right], []
    return [sorted(story) for story in grouped if story]


def severity(rules, answer):
    """The middle one of three levels: the rules' and the two readers'. Level 5 needs both readers. Without their answers the rules stand."""
    first, second = (LEVELS.get((answer or {}).get(reader)) for reader in ("first", "second"))
    if first is None or first == rules and rules < 5 or second is None:
        return rules
    middle = sorted((rules, first, second))[1]
    return 4 if middle == 5 and min(first, second) < 5 else middle
