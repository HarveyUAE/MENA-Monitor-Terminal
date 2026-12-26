# News intelligence trial

The [trial workflow](../.github/workflows/news-shadow.yml) compares an AI reading of publisher reports with the collector in parallel. The live feed, its ranking, the reader, risk assessments and prompts never consume the trial cache. Nothing promotes the experimental ranking automatically.

## Spending and stop controls

The first reservation opens 168 consecutive two-hour UTC slots, with a final cutoff at 00:00 UTC on 10 January 2027. Missed slots expire. The trial can start on merge, on the two-hour schedule or by manual dispatch on main. The default command `python scripts/news_shadow.py` only reports the queue. It never sends a request.

* Set the repository variable `NEWS_SHADOW_DISABLED` to `true` to skip future jobs. To lower the daily limit, set `NEWS_SHADOW_DAILY_USD` in dollars. Zero disables spending. Jobs already in progress can finish.
* Each slot reserves $0.03 using the shared ledger before it can use the API key. Maximum estimated exposure is $0.36 per UTC day and $5.04 for the trial. The job skips a slot if its full allowance would cross 75% of the configured shared AI budget. Concurrent unrelated jobs can change that shared total.
* A successful settlement refunds unused capacity. A timeout retains the request allowance. Interrupted runs can leave the entire reservation in place. There is no automatic provider fallback. Leave the ledger intact to prevent duplicate reservations.
* These are conservative estimates at the standard short-context rates in [news_trial_budget.py](../scripts/news_trial_budget.py), not a vendor billing guarantee. The meter uses prompt bytes plus framing overhead and the output token ceiling before each request. It then counts returned input and total tokens, including reasoning. Check [provider prices](https://developers.openai.com/api/docs/pricing/) before any extension. Hosting and other jobs are outside this estimate.

## What is compared

Each run sends eligible public wire headlines for embedding once per retained revision. For up to 80 pending reports, the routine model sees the current headline and a short publisher excerpt, publication times and at most two earlier candidate headlines selected by vector similarity and existing grouping. High-severity reports take priority. Regional records outside the English wire stay excluded. No model receives the API key in its prompt, reader data or internal analysis.

The classifier proposes a relationship to an earlier report, evidence status and quoted actor, action, target and place. Only exact matching source offsets, constrained labels, source identifiers and compressed vectors are cached. Offsets refer to the normalized text from `report(row)`. A stronger model independently reviews at most four selected high-severity disagreements or sensitive changes per run. No automatic corrections follow. Controls reject invalid links and remove stale dependencies. Reports can age out before evaluation. An unchanged report with no new evidence need not be classified again. Current cache entries age out with the feed on subsequent runs. Git history retains prior snapshots.

## Read the results

Open the workflow job summary for costs and coverage, or inspect [news-shadow.json](../data/news-shadow.json). History contains overlapping snapshots. Sum only per-run spending and new decisions, never repeated coverage totals. [The ledger](../data/ai-usage/news_shadow.json) includes unresolved reservations. Use `python scripts/ai_usage.py` for recent usage across jobs.

* Compare both rankings on the same fully assessed, unambiguous collector events. Only the capped freshness adjustment changes. The two lists of five are a sensitivity check on the eligible subset. They cannot reproduce a reader's filters or the full production list.
* Inspect the example source IDs in the feed at the same commit. Check whether the proposed parent describes the same actor, action, target, location and time. Confirm whether a repeat, reversal, revision or fresh development was correctly labelled.
* Sample both disagreements and agreements across theatres. Have reviewers label the examples without seeing either ranking. Count false merges, false splits, repeated milestones, missed changes and missed serious events separately. Report the denominator, spend, coverage gaps and unresolved cases. A flag or model agreement alone cannot establish correctness. Keep production unchanged unless independent review shows a gain without a loss of critical coverage.
