"""Measure and refit the weights in same_event.py on editions grouped by AI readers.

python scripts/fit_same_event.py          how the site groups each labelled day, against the labels
python scripts/fit_same_event.py --fit    the weights the "fit" days give (needs numpy, which the site itself does not use)

Keep the "check" days out of every fit: they say how the grouping does on news it has not seen. A change judged by looking at them needs a
newly labelled day.
"""
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

import fetch_feeds as f
import same_event

FIXTURE = Path(__file__).resolve().parents[1] / "tests/fixtures/same-event-benchmark.json.gz"
FIELDS = ("t", "source", "label", "grade", "theatre", "tag", "title", "summary")


def days():
    return json.loads(gzip.decompress(FIXTURE.read_bytes()))["days"]


def reports(day):
    """The day's reports as the collector holds them, each with its labelled ``event`` (None: on its own) and whether it is only ``about`` it."""
    return [dict(zip(FIELDS, row), event=row[8] or -i, about=bool(row[9]), url=f"https://example.org/{i}", countries=[], entities=[])
            for i, row in enumerate(day["reports"], 1)]


def agreement(day, matches=None):
    """How many stories hold a report of another event, how many reports those are, how many events sit on more than one card, and how many
    reports sit outside their event's main card."""
    rows, loose = reports(day), {frozenset(pair) for pair in day["loose"]}
    f.enrich(rows, max(f.to_utc(row["t"]) for row in rows), matches=matches)
    rows = [row for row in rows if not row["title"].startswith("UKMTO #")]       # notices follow their own numbering
    stories, events = {}, {}
    for row in rows:
        stories.setdefault(row["eventKey"], []).append(row)
        if not row["about"]:
            events.setdefault(row["event"], []).append(row["eventKey"])
    fits = lambda a, b: a == b or frozenset((a, b)) in loose
    found = Counter(stories=0, mixed=0, misplaced=0, events=0, split=0, outside=0)
    for members in stories.values():
        if len(members) > 1:
            held = Counter(row["event"] for row in members)
            strangers = len(members) - max(sum(n for other, n in held.items() if fits(other, event)) for event in held)
            found += Counter(stories=1, mixed=int(strangers > 0), misplaced=strangers)
    for cards in events.values():
        if len(cards) > 1:
            outside = len(cards) - max(Counter(cards).values())
            found += Counter(events=1, split=int(outside > 0), outside=outside)
    return found


def fit(chosen, ridge=1.0):
    import numpy as np
    names, X, y, w = list(same_event.WEIGHTS), [], [], []
    for day in chosen:
        rows, loose = reports(day), {frozenset(pair) for pair in day["loose"]}
        edition = f.edition_of(rows)
        pairs = [(i, j, rows[i], rows[j]) for i, j in edition.near()]
        pairs = [(i, j, a["event"] == b["event"]) for i, j, a, b in pairs if not f.conflict(a["title"], b["title"])
                 and frozenset((a["event"], b["event"])) not in loose and not (a["event"] == b["event"] and (a["about"] or b["about"]))]
        size = Counter(rows[i]["event"] for i, _, same in pairs if same)
        for i, j, same in pairs:
            X.append([edition.features(i, j)[name] for name in names])
            y.append(float(same))
            w.append(size[rows[i]["event"]] ** -.5 if same else 1.0)       # a big event has many pairs and is still one event
    X, y, w, b = np.array(X), np.array(y), np.array(w), np.zeros(len(names))
    penalty = ridge * np.array([name != "start" for name in names], float)
    for _ in range(60):
        p = 1 / (1 + np.exp(-np.clip(X @ b, -30, 30)))
        step = np.linalg.solve((X * (w * p * (1 - p))[:, None]).T @ X + np.diag(penalty + 1e-6), X.T @ (w * (p - y)) + penalty * b)
        b -= step
        if abs(step).max() < 1e-6:
            break
    return dict(zip(names, (float(f"{value:.3g}") for value in b)))


if __name__ == "__main__":
    if "--fit" in sys.argv:
        print(json.dumps(fit([day for day in days() if day["use"] == "fit"]), indent=1))
    else:
        for day in days():
            print(day["day"], day["use"], dict(agreement(day)))
