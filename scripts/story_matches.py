"""The answers of two AI readers about story matches that the rules leave in doubt, and how the collector applies them.

settle_stories.py asks the readers and writes data/story-matches.json. docs/STORY-MATCHING.md describes the method.
"""
import json
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / "data/story-matches.json"


def load(path=FILE):
    """What the readers have answered so far: {"<report>-<report>": {"verdict": "same", "different" or "open", ...}}. An unreadable file is no answer."""
    try:
        rows = json.loads(Path(path).read_text(encoding="utf-8"))["answers"]
        return {key: row for key, row in rows.items() if row["verdict"] in ("same", "different", "open") and key.count("-") == 1}
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return {}


def settle(stories, names, answers, apart=lambda left, right: False):
    """The rules' stories (lists of report numbers) with the answers applied. ``names`` holds each report's name in the answers. Two stories with
    reports that the readers tell apart do not join, and neither do two that the rules know to be apart."""
    where = {}
    for n, name in enumerate(names):
        where.setdefault(name, n)
    same, different, leaves = [], set(), set()
    for key, answer in answers.items():
        a, b = (where.get(name) for name in key.split("-"))
        if a is None or b is None or a == b:
            continue
        if answer["verdict"] == "same":
            same.append((-answer.get("p", 0), min(a, b), max(a, b)))
        elif answer["verdict"] == "different":
            different.add(frozenset((a, b)))
            if answer.get("leaves") in (names[a], names[b]):
                leaves.add((a, b) if answer["leaves"] == names[a] else (b, a))
    stories = [list(story) for story in stories]
    at = {n: k for k, story in enumerate(stories) for n in story}
    for n, other in sorted(leaves):
        if at[n] == at[other]:
            stories[at[n]].remove(n)
            at[n] = len(stories)
            stories.append([n])
    for _, a, b in sorted(same):        # the surest first
        left, right = at[a], at[b]
        if left == right or apart(stories[left], stories[right]) or any(frozenset((i, j)) in different for i in stories[left] for j in stories[right]):
            continue
        for n in stories[right]:
            at[n] = left
        stories[left], stories[right] = stories[left] + stories[right], []
    return [sorted(story) for story in stories if story]
