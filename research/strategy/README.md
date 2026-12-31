# Strategic Analysis research pilot

Run with Python 3.10+ from research/strategy.

    python -m unittest -v
    python strategic.py
    python strategic.py --feed /path/to/feed.json --book pilot.json
    python intake.py /private/timeline.json PINNED_NUMERIC_USER_ID

Both commands emit JSON only to stdout. The offline commands above use no publisher requests, credentials, scheduler,
generated assets, LLM calls or production consumers. Keep private inputs and output
outside the site checkout. Treat all fields as untrusted data. Never render raw HTML
or follow links automatically. Use the checked-in book or a trusted reviewed copy.

## Intake and editorial decisions

Supply an authorized public X timeline page with author expansion, username,
protected, author_id, created_at, referenced_tweets and in_reply_to_user_id.
Independently confirm the numeric author ID first. A saved response cannot prove
its own authenticity, completeness or field selection. Check pagination and edits.
No live access or ID is provisioned. The historical Arabic example is a secondary
mirror paraphrase with an inferred year. Do not harvest the mirror. Confirm the
original before relying on it. Feed name mentions are leads only. No mention
does not establish inactivity. RSS or profile discovery does not prove authorship.

Add short paraphrases manually in pilot.json, one per original document. Keep
coauthors together. Review original language, translation, provenance, affiliations,
syndication and corrections with a second reader. The claim and hypothesis describe
the source. Assumption, alternative, watch and weakener are editorial prompts.
All remain unverified. Topic matches use literal terms against title and summary,
at most ten event keys per review, latest first. Matching may miss inflections and
find unrelated material. A partial or stale snapshot cannot establish absence.
Never count matches as independent evidence. Dates have day precision only.

## Evaluation gate

The 90-day flag marks calendar recency only. These hand-selected examples are
not a backtest. Before starting a separate 30-day observation period, register
a sampling rule covering all eligible posts and log missing pages, translations,
edits, deletions and abstentions. Retain a contemporaneous blind desk comparator.
Review claim accuracy, novel leads, time advantage and repeated directional errors
separately. Intent is never a binary forecast. No automatic promotion.

Optional --forecasts accepts an externally curated, frozen JSON array for one
cohort. See ROW in test_strategy.py. Use one preselected explicit binary forecast
per canonical question and independent source lineage. Freeze the criterion,
probability, baseline and horizon before observation. Require independent outcome
adjudication after the horizon. Unresolved rows need event and status. Duplicate
or ambiguous groups are excluded wholesale. pairedBrier gives mean squared errors
in analyst, baseline order, lower is better. Null means no eligible pairs.
The 24-hour capture cutoff is a conservative pilot assumption. File timestamps,
reviewer attestations, semantic aliases, common ownership and baseline vintage
cannot be independently authenticated by this CLI. Do not use diagnostics as a
performance record. No rankings or live influence until a durable prospective log,
source rights, independent provenance review and production isolation tests exist.

## Live pilot

The strategic-shadow workflow runs live.py on pilot changes and every six hours on
main. It reads the checked-out feed, rejects empty or >120-minute-old inputs and
reports aggregate discovery counts in the Actions summary. On main only, it checks
one public Substack RSS page when the operator holds list is available. Its count
covers recent unique links visible on that page only. No X access is implied.
Unavailable, skipped and held are gaps. A green run alone does not prove coverage.
Set STRATEGIC_DISABLED=true to stop subsequent runs or STRATEGIC_PUBLICATION_DISABLED=true
to stop external checks. Cancel an active run separately. Revert the pilot merge
for removal. No production data migration or score rollback is needed.
