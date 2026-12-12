"""Score independent editorial review results alongside the production coverage window."""
import argparse
import json
from pathlib import Path

CRITICAL = {"fabricated-fact", "reversed-meaning", "wrong-attribution", "stale-correction",
            "disputed-number", "wrong-legal-stage"}
CONCLUSIONS = {"supported", "unsupported", "uncertain"}


def editorial(rows):
    if not isinstance(rows, list):
        raise ValueError("Cases must be a list")
    seen = set()
    reviewed = published = supported = clauses = citations = resolved = omissions = 0
    critical = {}
    for case in rows:
        if not isinstance(case, dict):
            raise ValueError("Invalid editorial case")
        revision = case.get("revision")
        if not isinstance(revision, str) or not revision or revision in seen:
            raise ValueError("Missing or duplicate event revision")
        seen.add(revision)
        if case.get("reviewed") is not True:
            continue
        flags = case.get("critical", [])
        if not isinstance(flags, list) or any(not isinstance(flag, str) or flag not in CRITICAL for flag in flags):
            raise ValueError(f"Invalid critical error category for {revision}")
        if flags:
            critical[revision] = sorted(set(flags))
        if case.get("outcome") == "headline-only":
            if type(case.get("falseOmission")) is not bool:
                raise ValueError(f"Headline-only case {revision} needs a false-omission decision")
            omissions += case["falseOmission"]
        elif case.get("outcome") == "published":
            published += 1
            lines = case.get("clauses")
            if not isinstance(lines, list) or not lines:
                raise ValueError(f"Published case {revision} needs clause decisions")
            for line in lines:
                result = line.get("support")
                refs = line.get("citations")
                if result not in CONCLUSIONS or not isinstance(refs, list) or not refs or any(type(ref) is not bool for ref in refs):
                    raise ValueError(f"Clause in {revision} needs a support decision and citation results")
                clauses += 1
                supported += result == "supported"
                citations += len(refs)
                resolved += sum(refs)
        else:
            raise ValueError(f"Unknown outcome for {revision}")
        reviewed += 1
    return {
        "casesReviewed": reviewed, "publishedCases": published, "headlineOnlyCases": reviewed - published,
        "falseOmissions": omissions, "clausesReviewed": clauses, "clausesSupported": supported,
        "clauseSupport": supported / clauses if clauses else None, "citationsResolved": resolved,
        "citationsReviewed": citations, "criticalErrors": critical,
        "passed": reviewed >= 100 and clauses > 0 and supported * 100 >= clauses * 98
        and resolved == citations and not critical,
    }


def score(review, ledger):
    if review.get("version") != 1:
        raise ValueError("Unsupported editorial result format")
    audit = editorial(review.get("cases"))
    stats = ledger.get("gate") or {}
    opening = list(sorted((ledger.get("days") or {}).items()))[-7:]
    days = len(opening)
    observations = sum(row["topEvents"] for _, row in opening)
    count = sum(row["withUpdate"] for _, row in opening)
    complete = days == 7 and observations == 70 and stats.get("complete") is True
    coverage = {
        "days": days, "complete": complete, "eventsWithUpdate": count, "rankedEvents": observations,
        "coverage": count / observations if observations else None,
        "daysMeetingTarget": sum(row["topEvents"] == 10 and row["withUpdate"] >= 8 for _, row in opening),
        "passed": complete and count >= 56,
    }
    return {"editorial": audit, "coverage": coverage, "passed": audit["passed"] and coverage["passed"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("editorial_results", type=Path)
    parser.add_argument("coverage_ledger", type=Path)
    args = parser.parse_args()
    result = score(json.loads(args.editorial_results.read_text()), json.loads(args.coverage_ledger.read_text()))
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
