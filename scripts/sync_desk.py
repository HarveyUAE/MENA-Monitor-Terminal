#!/usr/bin/env python3
"""Merge a candidate data/desk.json into main without clobbering newer enrichment, and enforce holds.

The site no longer reads the Claude analysis branch. The 15-minute job runs this with --holds-only, which
applies editorial holds and moves older briefs to the archive. Merging a candidate file is kept for manual use.
"""
import json
import os
import sys
from copy import deepcopy
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atomic_io import write_json  # noqa: E402
from fetch_feeds import held_news_urls, mentions_held, moderation_url, news_url_allowed  # noqa: E402
from theatre_merge import retire  # noqa: E402

MAIN_PATH = "data/desk.json"
HISTORY_PATH = "data/level-history.json"
HISTORY_DAYS = 180
# Every visitor downloads desk.json, so it carries only the newest briefs. Older editions move to a separate
# archive that the page loads only when a reader opens the Brief view.
BRIEF_ARCHIVE_PATH = "data/briefs-archive.json"
BRIEFS_KEPT = 3
BRIEF_ARCHIVE_DAYS = 120
DESK_SIZE_WARN_BYTES = 650_000


def _parse_ts(val):
    if not val or not isinstance(val, str):
        return None
    s = val.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        try:
            return datetime.strptime(s, "%d %b %Y").replace(tzinfo=timezone.utc)
        except ValueError:
            return None


def _latest_ts(doc):
    return _parse_ts(doc.get("asOf")) or _snapshot_ts(doc) or datetime(1970, 1, 1, tzinfo=timezone.utc)


def _snapshot_ts(doc):
    snap_rows = _cols(doc).get("snapshot") or []
    snap = dict(_rows(snap_rows)).get("latest", {})
    return _parse_ts(snap.get("updated")) or _parse_ts(snap.get("asOf"))


def _newer(current, incoming, envelope_newer):
    old = _parse_ts(current.get("updated") or current.get("asOf"))
    new = _parse_ts(incoming.get("updated") or incoming.get("asOf"))
    if not new:
        return not old and envelope_newer
    return not old or new > old or (new == old and envelope_newer)


def _merge_rows(old_rows, new_rows, envelope_newer, accept=None, *, clock=_newer):
    merged = dict(old_rows)
    for key, row in new_rows:
        old = merged.get(key)
        if (old is None or clock(old, row, envelope_newer)) and (accept is None or accept(old or {}, row)):
            merged[key] = row
    return [[key, row] for key, row in merged.items()]


def _brief_newer(current, incoming, envelope_newer):
    def version(row):
        return next((stamp for field in ("publishedAt", "generatedAt", "date")
                     if (stamp := _parse_ts(row.get(field)))), None)

    old, new = version(current), version(incoming)
    if new and old and new != old:
        return new > old
    return bool(new and not old) or (old == new and envelope_newer)


PUBLISHED_WEIGHTS = dict(political=.20, security=.20, macro=.15, fx=.15, energy=.10, credit=.20)
SCORE_COUNTRIES = frozenset("AE SA QA KW OM BH EG IQ JO IR IL TR LB SD YE SY LY TN DZ MA".split())


def _complete_scorecard(old, new):
    """Protect published scores against partial, duplicate and incompatible releases."""
    cards = new.get("countries")
    if not isinstance(cards, list) or not cards:
        return False
    ids = {c["id"] for c in cards if isinstance(c, dict) and isinstance(c.get("id"), str) and c["id"].strip()}
    if len(ids) != len(cards):
        return False
    # Old country directories carried IDs only. Never let that fallback replace a score model.
    if any(k in row for row in (old, new) for k in ("dims", "weights")):
        dims = new.get("dims")
        if (not isinstance(dims, list) or len(dims) != len(PUBLISHED_WEIGHTS)
                or not all(isinstance(k, str) for k in dims) or set(dims) != PUBLISHED_WEIGHTS.keys()
                or new.get("weights") != PUBLISHED_WEIGHTS or ids != SCORE_COUNTRIES):
            return False
        return all(type(c.get(k)) is int and 1 <= c[k] <= 10 for c in cards for k in dims)
    old_ids = {row["id"] for row in old.get("countries", []) if isinstance(row, dict) and isinstance(row.get("id"), str)}
    return old_ids <= ids and all(set(c) == {"id"} for c in cards)


def _merge_context(old, new, envelope_newer):
    theatres = {}
    for context in (old, new):
        for key, row in context.get("theatres", {}).items():
            dated = {**row, "asOf": row.get("asOf") or context.get("asOf")}
            current = theatres.get(key)
            if current is None or _newer(current, dated, envelope_newer):
                # A fresh assessment can omit standing background such as actor profiles.
                if current and not row.get("asOf") and all(current.get(k) == v for k, v in row.items() if v):
                    continue
                theatres[key] = {**(current or {}), **{k: v for k, v in dated.items() if v}}
    if not theatres:
        return []
    newest = max((_parse_ts(row.get("asOf")) for row in theatres.values()),
                 key=lambda stamp: stamp or datetime.min.replace(tzinfo=timezone.utc))
    return [["theatres", {"asOf": newest.date().isoformat() if newest else None,
                          "theatres": theatres}]]


KEYED_MERGE = ("scenarios", "scorecards", "profiles", "markets")


def _rows(value):
    """A collection is a list of [key, object] rows. Anything else counts as absent."""
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, list) and len(row) == 2 and isinstance(row[0], str) and isinstance(row[1], dict)]


def _cols(doc):
    cols = doc.get("cols") if isinstance(doc, dict) else None
    return cols if isinstance(cols, dict) else {}


def _preserve_index_release(current, candidate):
    """A later desk assessment need not include the independent close collector's release."""
    def managed_ids(row):
        indices = row.get("indices")
        if not isinstance(indices, list):
            return set()
        return {item["id"] for item in indices if isinstance(item, dict) and isinstance(item.get("id"), str)
                and item.get("closeStatus") in ("closed", "unverified") and "preWarAnchor" in item}

    published = managed_ids(current)
    checked = _parse_ts(current.get("autoCheckedAt"))
    incoming = _parse_ts(candidate.get("autoCheckedAt"))
    if published and (published - managed_ids(candidate) or (checked and (not incoming or incoming <= checked))):
        return {**candidate, "indices": deepcopy(current["indices"]), "autoCheckedAt": current.get("autoCheckedAt")}
    return candidate


def merge_desk(current, incoming):
    """Merge a candidate desk into the published one, collection by collection.

    The newer envelope wins for most collections, but a collection that is missing, empty or malformed on the
    winning side never wipes the other side's published rows. Scenarios, scorecards, profiles, markets and
    context are merged row by row with their own date rules.
    """
    envelope_newer = _latest_ts(incoming) > _latest_ts(current)
    old, new = _cols(current), _cols(incoming)
    preferred, other = (new, old) if envelope_newer else (old, new)
    merged = deepcopy(incoming if envelope_newer else current)
    cols = merged["cols"] = {}
    for key in dict.fromkeys([*preferred, *other]):
        use = preferred if _rows(preferred.get(key)) or not _rows(other.get(key)) else other
        cols[key] = deepcopy(use[key] if key in use else other[key])
    if _rows(old.get("briefs")) or _rows(new.get("briefs")):
        cols["briefs"] = sorted(_merge_rows(_rows(old.get("briefs")), _rows(new.get("briefs")),
                                           envelope_newer, clock=_brief_newer), reverse=True)
    if _rows(old.get("snapshot")) or _rows(new.get("snapshot")):
        cols["snapshot"] = deepcopy(_merge_rows(_rows(old.get("snapshot")), _rows(new.get("snapshot")),
                                                envelope_newer))
    for key in KEYED_MERGE:
        if _rows(old.get(key)) or _rows(new.get(key)):
            rule = _complete_scorecard if key == "scorecards" else None
            candidates = _rows(new.get(key))
            if key == "profiles":
                # A mismatched country or malformed economy must not replace a dated profile.
                candidates = [(code, row) for code, row in candidates
                              if row.get("id") == code and isinstance(row.get("economy", {}), dict)]
            if key == "markets":
                gulf = dict(_rows(old.get(key))).get("gulf", {})
                candidates = [(code, _preserve_index_release(gulf, row) if code == "gulf" else row)
                              for code, row in candidates]
            cols[key] = _merge_rows(_rows(old.get(key)), candidates, envelope_newer, rule)
    old_context, new_context = dict(_rows(old.get("context"))), dict(_rows(new.get("context")))
    if old_context or new_context:
        merged_context = _merge_context(_theatres_of(old_context), _theatres_of(new_context), envelope_newer)
        if merged_context:
            cols["context"] = merged_context
    # A later market snapshot can still predate the last independent regional review.
    prior = dict(_rows(old.get("snapshot"))).get("latest", {})
    selected = dict(_rows(cols.get("snapshot"))).get("latest", {})
    reviewed = _parse_ts(prior.get("levelsAssessedAt"))
    incoming_time = _parse_ts(selected.get("levelsAssessedAt") or selected.get("updated"))
    if reviewed and (not incoming_time or reviewed > incoming_time):
        for key in ("theatres", "states", "levelsAssessedAt", "levelsModel"):
            if key in prior:
                selected[key] = deepcopy(prior[key])
    return merged


def _theatres_of(context):
    value = context.get("theatres")
    theatres = value.get("theatres") if isinstance(value, dict) else None
    return {"theatres": theatres if isinstance(theatres, dict) else {}, "asOf": value.get("asOf") if isinstance(value, dict) else None}


ITEM_COLLECTIONS = ("news", "research", "regwire")
DOCUMENT_COLLECTIONS = ("briefs", "reports")


def _hold_scenario(scen, holds):
    """Withdraw the affected evidence and its display text, retaining the forecast and its rules."""
    def held(url):
        return mentions_held({"url": url}, holds)

    removed = 0
    notice = "Evidence withdrawn pending review."
    resolution = scen.get("resolution") or {}
    if held(resolution.get("evidenceUrl")):
        # An outcome must not count for scoring (including as a parent) without a public citation.
        del resolution["evidenceUrl"]
        removed += 1
    if mentions_held(scen.get("stateRefs"), holds):
        scen["stateRefs"] = [r for r in scen["stateRefs"] if not mentions_held(r, holds)]
        scen["currentState"] = notice
        scen.pop("asWritten", None)  # never restore a held state when a correction expires
        removed += 1
    for key, field in (("keyAssumptions", "note"), ("indicators", "current")):
        for row in scen.get(key) or []:
            if held(row.get("url")) or held(row.get("source")):
                row.pop("url", None)
                row.pop("source", None)
                row[field] = notice
                row["status"] = "withdrawn"
                removed += 1
    cases = scen.get("cases") or []
    for case in cases:
        posts = case.get("signposts") or []
        keep = [post for post in posts if not mentions_held(post, holds)]
        if len(keep) != len(posts):
            case["signposts"] = keep
            removed += len(posts) - len(keep)
    changes = scen.get("changes") or []
    for change in changes:
        # A summary can repeat any move's note, including one absent from a legacy source list.
        prior = removed
        affected = set()
        for entry in [change, *(change.get("moves") or [])]:
            urls = entry.get("src") or []
            keep = [u for u in urls if not held(u)]
            if len(keep) == len(urls):
                continue
            entry["src"] = keep
            removed += len(urls) - len(keep)
            if entry is not change:
                affected.add(entry.get("id"))
                entry["note"] = notice
        if removed == prior:
            continue
        change["text"] = notice
        if change is changes[-1]:
            for case in cases:
                if not affected or case.get("id") in affected:
                    case.pop("lastNote", None)
    return removed


PROFILE_WITHDRAWN = "Evidence withdrawn pending review"


def clear_profile_analysis(prof):
    """Clear the fields generated together from the review's shared evidence."""
    for field in ("summary", "politics", "watch"):
        prof.pop(field, None)
    for field, detail in (("keyActors", "stance"), ("whatMoves", "why")):
        for row in prof.get(field) or []:
            if isinstance(row, dict):
                row.pop(detail, None)
    if isinstance(prof.get("economy"), dict):
        prof["economy"].pop("notes", None)


def apply_profile_holds(doc, holds):
    """A shared citation can support any narrative field. Exposure has its own per-channel evidence."""
    removed = 0
    for _, prof in _rows(_cols(doc).get("profiles")):
        review = prof.get("review") if isinstance(prof.get("review"), dict) else {}
        # Older withdrawals did not identify which part of the profile lost support.
        general = review.get("status") == PROFILE_WITHDRAWN and review.get("withdrawalScope") != "channels"
        sources = prof.get("sources") or []
        keep = [row for row in sources if not mentions_held(row, holds)]
        lost = len(sources) - len(keep)
        general = general or bool(lost)
        exposure = prof.get("exposure") if isinstance(prof.get("exposure"), dict) else {}
        evidence = prof.get("exposureEvidence") if isinstance(prof.get("exposureEvidence"), dict) else {}
        changed = False
        for key in sorted(set(exposure) | set(evidence)):
            entry = evidence.get(key) if isinstance(evidence.get(key), dict) else {}
            refs = entry.get("refs")
            independent = (entry.get("status") in ("cited", "carried") and isinstance(refs, list) and refs
                           and all(isinstance(r, dict) and moderation_url(r.get("url")) for r in refs))
            if mentions_held(refs, holds) or (general and key in exposure and not independent):
                exposure.pop(key, None)
                evidence[key] = {"status": "withdrawn", "refs": []}
                if entry.get("reviewedOn"):
                    evidence[key]["reviewedOn"] = entry["reviewedOn"]
                changed = True
        if general:
            before = deepcopy(prof)
            clear_profile_analysis(prof)
            changed |= before != prof or review.get("withdrawalScope") != "general"
        if lost or changed:
            prof["sources"] = keep
            prof["exposureEvidence"] = evidence
            prof["review"] = {**review, "status": PROFILE_WITHDRAWN,
                              "withdrawalScope": "general" if general else "channels"}
            prof.pop("triedAt", None)  # the previous attempt predated the withdrawal
            removed += lost or 1
    return removed


def apply_holds(doc, holds):
    """Remove rows that cite a held URL from the desk before it is published.

    News, research and regulatory-wire rows are dropped one by one. A brief or deep dive that cites a held
    URL anywhere is withheld whole, because its text may be built on the held story. Returns the rows removed.
    """
    removed = apply_profile_holds(doc, holds)
    cols = _cols(doc)
    if not holds:
        return removed
    if mentions_held(doc.get("reviewDrafts"), holds):
        doc.pop("reviewDrafts")
        removed += 1
    for _, snap in _rows(cols.get("snapshot")):
        for row in [*(snap.get("theatres") or {}).values(), *(snap.get("states") or {}).values()]:
            if mentions_held(row.get("refs"), holds):
                row.update(refs=[], line="Evidence withdrawn pending review.", basis="structural")
                removed += 1
    for _, scores in _rows(cols.get("scorecards")):
        for card in scores.get("countries", []):
            if mentions_held(card.get("reviewSources"), holds):
                card.update(reviewSources=[], note="Evidence withdrawn pending review.", confidence="low")
                removed += 1
            withdrawn = set()
            for dim, url in list((card.get("src") or {}).items()):
                if mentions_held({"url": url}, holds):
                    withdrawn.add(dim)
                    del card["src"][dim]
                    card.setdefault("why", {})[dim] = "Source withdrawn pending review."
                    removed += 1
            evidence = card.get("dimensionEvidence") or {}
            for dim, entry in evidence.items():
                if mentions_held(entry.get("lastSource"), holds):
                    if dim in withdrawn or entry.get("status") == "cited":
                        card.setdefault("why", {})[dim] = "Source withdrawn pending review."
                        entry["status"] = "withdrawn"
                    # Historical support for an uncited judgment can also be withdrawn.
                    entry.pop("lastSource", None)
                    entry.pop("supportedOn", None)
                    card.get("basisDates", {}).pop(dim, None)
                    if dim not in withdrawn:
                        removed += 1
            if evidence:
                card["evidenceCoverage"] = {"cited": sum(e["status"] == "cited" for e in evidence.values()),
                                            "total": len(evidence)}
        if scores.get("evidenceCoverage"):
            cards = scores.get("countries", [])
            cited = [c.get("evidenceCoverage", {}).get("cited", 0) for c in cards]
            scores["evidenceCoverage"].update(countriesWithReports=sum(bool(c.get("reviewSources")) for c in cards),
                                              countriesWithCitations=sum(bool(n) for n in cited), cited=sum(cited))
    for _, snap in _rows(cols.get("snapshot")):
        for point in (snap.get("chokepoints") or {}).values() if isinstance(snap.get("chokepoints"), dict) else ():
            if not isinstance(point, dict):
                continue
            if mentions_held(point.get("insurance"), holds):
                point.pop("insurance")
                removed += 1
            history = point.get("history")
            if isinstance(history, list) and mentions_held(history, holds):
                point["history"] = [item for item in history if not mentions_held(item, holds)]
                removed += len(history) - len(point["history"])
            facts = point.get("criteria")
            if isinstance(facts, list) and mentions_held(facts, holds):
                point["evidenceWithdrawn"] = True
                point["criteria"] = [f for f in facts if not mentions_held(f, holds)]
                removed += len(facts) - len(point["criteria"])
    for _, ctx in _rows(cols.get("context")):
        for th in (ctx.get("theatres") or {}).values() if isinstance(ctx.get("theatres"), dict) else ():
            views = th.get("disagree") if isinstance(th, dict) else None
            if isinstance(views, list) and mentions_held(views, holds):
                th["disagree"] = [v for v in views if not mentions_held(v, holds)]
                if len(th["disagree"]) < 2:
                    th.pop("question", None)
                removed += len(views) - len(th["disagree"])
    for _, scen in _rows(cols.get("scenarios")):
        removed += _hold_scenario(scen, holds)
    for key in (*ITEM_COLLECTIONS, *DOCUMENT_COLLECTIONS):
        rows = cols.get(key)
        if not isinstance(rows, list):
            continue
        if key in ITEM_COLLECTIONS:
            keep = [row for row in rows if not (isinstance(row, list) and len(row) == 2 and isinstance(row[1], dict)
                                                and not news_url_allowed(row[1], holds))]
        else:
            keep = [row for row in rows if not mentions_held(row, holds)]
        removed += len(rows) - len(keep)
        cols[key] = keep
    return removed


def _snap_theatres(doc):
    rows = (doc.get("cols") or {}).get("snapshot") or []
    if rows and isinstance(rows[0], list) and len(rows[0]) > 1 and isinstance(rows[0][1], dict):
        th = rows[0][1].get("theatres")
        return rows[0][1], th if isinstance(th, dict) else {}
    return {}, {}


def stamp_level_changes(cur, cand):
    """Record each theatre's previous level and when it changed.

    When a candidate moves a theatre to a new level, keep the old level as
    ``prev`` and the candidate's snapshot time as ``changedAt``. When the level
    is unchanged, carry the last recorded change forward so the history is not
    lost on routine refreshes. Returns the number of theatres that moved.
    """
    _, old = _snap_theatres(cur)
    snap, new = _snap_theatres(cand)
    when = snap.get("levelsAssessedAt") or snap.get("updated") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    moved = 0
    for tid, t in new.items():
        if not isinstance(t, dict):
            continue
        o = old.get(tid) if isinstance(old.get(tid), dict) else {}
        try:
            n, p = int(t.get("level")), int(o.get("level"))
        except (TypeError, ValueError):
            continue
        if n != p:
            t["prev"], t["changedAt"] = p, when
            moved += 1
        elif "prev" not in t and o.get("prev") is not None and o.get("changedAt"):
            t["prev"], t["changedAt"] = o["prev"], o["changedAt"]
    return moved


def record_level_history(doc, path=HISTORY_PATH, now=None):
    """Keep a ledger of published level moves, newest first, from the snapshot's change stamps."""
    now = now or datetime.now(timezone.utc)
    try:
        with open(path, encoding="utf8") as source:
            old = json.load(source)["changes"]
    except (OSError, ValueError, KeyError, TypeError):
        old = []
    rows = {(row.get("theatre"), row.get("to"), row.get("at")): row for row in old}
    _, theatres = _snap_theatres(doc)
    for tid, t in theatres.items():
        if isinstance(t, dict) and t.get("prev") is not None and t.get("changedAt") and t.get("prev") != t.get("level"):
            row = {"theatre": tid, "from": t["prev"], "to": t.get("level"), "at": t["changedAt"]}
            rows.setdefault((tid, row["to"], row["at"]), row)
    cutoff = now - timedelta(days=HISTORY_DAYS)
    changes = sorted((row for row in rows.values() if (_parse_ts(row.get("at")) or now) >= cutoff),
                     key=lambda row: row.get("at", ""), reverse=True)
    if changes != old or not os.path.exists(path):
        write_json(path, {"version": 1, "changes": changes}, indent=1, newline=False)


def report_review_dates(doc, now=None):
    now = now or datetime.now(timezone.utc)
    cols = doc["cols"]
    tracked = [("Country risk scores", dict(cols.get("scorecards", [])).get("latest", {}), 7)]
    tracked += [(f"Scenario {key}", row, 2) for key, row in cols.get("scenarios", [])]
    for title, row, days in tracked:
        value = row.get("updated") or row.get("asOf")
        stamp = _parse_ts(value)
        prefix = "::warning::" if not stamp or now-stamp >= timedelta(days=days) else ""
        print(f"{prefix}{title} assessment date: {value or 'unavailable'}")


def archive_old_briefs(doc, holds=None, path=BRIEF_ARCHIVE_PATH, keep=BRIEFS_KEPT, now=None):
    """Keep the newest briefs in the desk and move older editions to the brief archive.

    The archive keeps editions for BRIEF_ARCHIVE_DAYS, newest first, and never repeats an edition the desk still
    carries. A brief that cites a held URL is dropped from the archive just as it is from the desk. Returns the
    number of editions moved out of the desk.
    """
    now = now or datetime.now(timezone.utc)
    cols = _cols(doc)
    rows = sorted(_rows(cols.get("briefs")), key=lambda row: row[0], reverse=True)
    recent, older = rows[:keep], rows[keep:]
    try:
        with open(path, encoding="utf8") as source:
            previous = _rows(json.load(source).get("briefs"))
    except (OSError, ValueError, AttributeError):
        previous = []
    archive = dict(previous)
    archive.update(older)  # the desk's copy of an edition is the freshest one
    kept = {key for key, _ in recent}
    cutoff = (now - timedelta(days=BRIEF_ARCHIVE_DAYS)).date().isoformat()
    archived = sorted(([key, row] for key, row in archive.items()
                       if key not in kept and key >= cutoff and not mentions_held([key, row], holds or set())),
                      key=lambda row: row[0], reverse=True)
    if archived != previous or (archived and not os.path.exists(path)):
        write_json(path, {"version": 1, "briefs": archived}, separators=(",", ":"), newline=False)
    if isinstance(cols.get("briefs"), list):
        cols["briefs"] = recent
    return len(older)


def warn_if_heavy(path=MAIN_PATH, limit=DESK_SIZE_WARN_BYTES):
    size = os.path.getsize(path) if os.path.exists(path) else 0
    if size > limit:
        print(f"::warning::data/desk.json is {size:,} bytes, above the {limit:,} byte budget. "
              "Every visitor downloads it; trim the largest collection.")
    return size


def enforce_holds_on_main(holds):
    """Apply the holds to the published desk and archive older briefs, with no candidate file."""
    if not os.path.exists(MAIN_PATH):
        return 0
    with open(MAIN_PATH, encoding="utf8") as source:
        cur = json.load(source)
    if not isinstance(cur, dict):
        return 0
    removed = apply_holds(cur, holds)
    moved = archive_old_briefs(cur, holds)
    if removed or moved:
        write_json(MAIN_PATH, cur, separators=(",", ":"), newline=False)
    if removed:
        print(f"Held URLs: removed {removed} row(s) from data/desk.json.")
    return removed


def main():
    holds = held_news_urls()
    if len(sys.argv) < 2:
        print("Usage: sync_desk.py <candidate_desk_json> | --holds-only", file=sys.stderr)
        return 0
    if sys.argv[1] == "--holds-only":
        enforce_holds_on_main(holds)
        return 0
    cand_path = sys.argv[1]
    if not os.path.exists(cand_path) or os.path.getsize(cand_path) == 0:
        print("Candidate desk.json missing or empty; keeping main.")
        enforce_holds_on_main(holds)
        return 0
    try:
        with open(cand_path, encoding="utf8") as source:
            cand = json.load(source)
    except Exception as e:
        print(f"Candidate desk.json invalid JSON ({e}); keeping main.")
        enforce_holds_on_main(holds)
        return 0
    if not isinstance(cand, dict) or not isinstance(cand.get("cols"), dict):
        print("Candidate desk.json missing 'cols'; keeping main.")
        enforce_holds_on_main(holds)
        return 0
    if not os.path.exists(MAIN_PATH):
        cand = merge_desk({}, cand)
        apply_holds(retire(cand), holds)
        archive_old_briefs(cand, holds)
        write_json(MAIN_PATH, cand, separators=(",", ":"), newline=False)
        print("Initialized data/desk.json from candidate.")
        warn_if_heavy()
        return 0

    with open(MAIN_PATH, encoding="utf8") as source:
        cur = json.load(source)
    if not isinstance(cur, dict):
        cur = {}
    merged = retire(merge_desk(deepcopy(cur), cand))
    apply_holds(merged, holds)
    moved_briefs = archive_old_briefs(merged, holds)
    moved = stamp_level_changes(cur, merged)
    report_review_dates(merged)
    record_level_history(merged)
    if merged == cur:
        print("Candidate contains no newer publishable analysis; keeping main.")
        warn_if_heavy()
        return 0
    if moved_briefs:
        print(f"Moved {moved_briefs} older brief(s) to {BRIEF_ARCHIVE_PATH}.")
    if moved:
        print(f"Theatre level changes recorded: {moved}.")
    write_json(MAIN_PATH, merged, separators=(",", ":"), newline=False)
    print(f"Synced analysis from candidate ({_latest_ts(cand).isoformat()}).")
    warn_if_heavy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
