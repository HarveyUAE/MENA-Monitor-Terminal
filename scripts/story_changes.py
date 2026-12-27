"""Reader-facing changes that still have supporting reports in this edition.

The clock records observation by the collector, not publication. Routine edits,
re-ranking or a previous report leaving the wire cannot originate a new fact.
"""
import re

from digest_quality import independent_sources
from key_events import figures, of_the_war, skipped
from news_index import confirmation_eligible, direct_official
from news_evidence import digest, lead_identity

LIMIT = 8
AMENDMENT = re.compile(r"^\s*(?:correction|retraction|clarification)\s*[:—-]", re.I)
FACTS = {"development", "number-change", "official", "confirmation"}


def corroborated(event):
    proof = event.get("evidence") or {}
    return (proof.get("status") == "confirmed" and not proof.get("partisanOnly")
            and (proof.get("independentCount") or 0) >= 2)


def reviewed(row):
    claim = row.get("approvedUpdate") or {}
    return claim if claim.get("kind") == "reviewed-claim" else {}


def revised_figure(old, row):
    # A single report has no earlier timeline row. Only accept a substitution
    # of one explicit count in otherwise identical copy, including decreases.
    a, b = old.get("title", ""), row.get("title", "")
    if not a or a == b or skipped(row) or re.sub(r"\d+", "#", a) != re.sub(r"\d+", "#", b):
        return False
    diffs = [(i, j) for i, j in zip(re.findall(r"\d+", a), re.findall(r"\d+", b)) if i != j]
    if len(diffs) != 1:
        return False
    before = figures(a)
    return any(unit in before and (before[unit][1], count[1]) == diffs[0]
               and not of_the_war(count[0], b) for unit, count in figures(b).items())


def still_supported(change, old, row, point, confirmed):
    kind = change["kind"]
    if kind == "confirmation":
        return (confirmed and confirmation_eligible(row)
                and old.get("reportingOrigin") == row.get("reportingOrigin"))
    if kind == "official":
        return direct_official(row)
    if kind in {"review", "withdrawal"}:
        return (reviewed(row) == reviewed(old) and old.get("title") == row.get("title")
                and bool(reviewed(row)) == (kind == "review"))
    if old.get("title") != row.get("title"):
        return False
    if kind == "dispute":
        return True  # active scope and lead checked in collect
    if kind == "correction":
        return (change.get("delta") == point.get("delta")
                and (point.get("kind") == kind or AMENDMENT.match(row["title"])))
    return not change.get("delta") or (point.get("kind") in FACTS and point.get("delta") == change["delta"])


def confirmation_source(rows, old_sources):
    # A number change, official statement or correction can occupy the same
    # timeline position as the second origin. Count independent families again
    # with retained reports first so a late-arriving older item is attributable.
    eligible = [r for r in rows if confirmation_eligible(r)]
    pool = [r for r in eligible if r["url"] in old_sources]
    if len(independent_sources(pool)) >= 2:
        return None
    for row in eligible:
        if row["url"] not in old_sources:
            pool.append(row)
            if len(independent_sources(pool)) >= 2:
                return row
    return None


def collect(event, rows, prior, old_sources, checked):
    """Keep only current pointers. Never copy a superseded headline or excerpt."""
    event.pop("changeHistory", None)
    if not checked or not prior or not prior.get("evidenceRevision"):
        return []
    current = {r["sourceId"]: r for r in rows if not r.get("claimRole")}
    steps = {s["url"]: s for s in event.get("timeline", []) if s.get("url")}
    previous = {s["url"]: s for s in prior.get("timeline", []) if s.get("url")}
    old_deltas = {s.get("delta") for s in previous.values() if s.get("delta")}
    old_ids = {sid for sid, _ in prior.get("evidenceSources", ())}
    had_official = any(r.get("sourceId") in old_ids and direct_official(r) and not r.get("claimRole")
                       for r in old_sources.values())
    confirmed = corroborated(event)
    contest = (event.get("evidence") or {}).get("contest") or {}
    active = contest.get("state") == "active"
    history = list(prior.get("changeHistory", ()))
    changes = []
    for change in prior.get("changeLog", []):
        row = current.get(change["sourceId"])
        if not row:
            continue
        if change["kind"] == "dispute" and (not active or change.get("delta") != contest["scope"]
                                             or row.get("title") != event.get("title")):
            continue
        old = old_sources.get(row["url"])
        point = steps.get(row["url"], {})
        if old and still_supported(change, old, row, point, confirmed):
            changes.append(change)

    ordered = sorted(current.values(), key=lambda r: (r.get("t", ""), r["sourceId"]))
    gained = confirmation_source(ordered, old_sources) if confirmed and not corroborated(prior) else None
    for row in ordered:
        url = row["url"]
        point = steps.get(url, {})
        old = old_sources.get(url)
        if old and (old.get("sourceId") not in old_ids or old.get("sourceVersion") == row["sourceVersion"]):
            continue
        before, after = reviewed(old or {}), reviewed(row)
        kind, delta = point.get("kind"), point.get("delta")
        reasons = []
        if before and not after:
            reasons.append("withdrawal")
        elif after and any(before.get(k) != after.get(k) for k in ("text", "stage", "status")):
            reasons.append("review")
        title_changed = not old or old.get("title") != row.get("title")
        if kind == "correction" or AMENDMENT.match(row.get("title", "")):
            if title_changed or delta != previous.get(url, {}).get("delta"):
                reasons.append("correction")
        elif (title_changed or direct_official(row)) and delta and delta not in old_deltas and kind in FACTS:
            reasons.append("number-change" if kind == "number-change" else "development")
            old_deltas.add(delta)
        elif old and revised_figure(old, row):
            # Do not store a superseded figure. The reader cites the current title.
            reasons.append("number-change")
            delta = None
        if not old and direct_official(row) and not had_official:
            reasons.append("official")
            had_official = True
        if row is gained:
            reasons.append("confirmation")
        for reason in reasons:
            entry = {"at": checked, "kind": reason, "sourceId": row["sourceId"]}
            if delta and reason in {"development", "number-change", "correction"}:
                entry["delta"] = delta
            # A dropped report may return. Remember fingerprints only, never
            # earlier text, and allow genuine revisions to the same live URL.
            signature = digest([reason, row["sourceId"], lead_identity(row.get("title")), entry.get("delta")])[:20]
            if not old and signature in history:
                continue
            if signature not in history:
                history.append(signature)
            changes.append(entry)
    if active:
        signature = digest(["dispute", contest["scope"]])[:20]
        anchor = next((r for r in ordered if r.get("title") == event.get("title")
                       and r.get("contestScope") == contest["scope"]), None)
        if anchor and signature not in history:
            history.append(signature)
            changes.append({"at": checked, "kind": "dispute", "sourceId": anchor["sourceId"],
                            "delta": contest["scope"]})
    if history:
        event["changeHistory"] = history[-24:]
    return changes[-LIMIT:]
