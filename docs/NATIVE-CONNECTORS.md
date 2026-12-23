# Native connector shadow backend

The scheduled headline collector and Cloudflare Worker remain the production source of truth. This independent GitHub Actions job uses provider REST APIs directly; ChatGPT, MCP sessions and browser logins are not required at runtime. No new Worker, datastore or package dependency is needed for phase one.

## Deployment and configuration

1. Merge the reviewed change; CI runs the mock tests with no provider credentials or network calls.
2. Open repository Settings → Secrets and variables → Actions. If the standalone API accounts permit the intended automated usage and redistribution, set repository (or independently restricted environment) secrets `EXA_API_KEY` and `FIRECRAWL_API_KEY`. Do not paste keys into chat, YAML, logs or repository files. ChatGPT OAuth connections do not supply standalone developer keys.
3. Optional: set `FMP_API_KEY` and the repository variable `MENA_FMP_SHADOW_ENABLED=true` only if the market-data plan permits this backend use. It retrieves a single Brent futures quote for validation; it does not export or publish the price, assert a contract month, or replace EIA spot data.
4. In Actions → Native connector shadow → Run workflow, choose **plan**. The report lists up to ten event IDs, their version and theatre. This incurs zero provider requests, even if secrets exist.
5. Confirm API allowances, latest terms, access and funding limits. Enable `MENA_CONNECTOR_SHADOW_ENABLED=true` as a repository variable only after that check. The job then runs daily at 05:47 UTC (09:47 UAE), or manually in **live** mode. Missing keys leave the evidence collector inert. Removing the enable flag disables all provider calls and scheduled executions. No branch other than main can invoke this workflow's live job.
6. Inspect the Actions summary log and one-day metadata-only artifact. This is a public repository: the artifact is not private. It excludes article body, snippets, titles, numerical prices and API keys. It may contain public record URLs and content hashes; do not enable the job unless provider terms allow that use. Do not publish raw provider responses. The only workflow token permission is contents:read.

Direct developer docs:
- Exa: https://exa.ai/docs/reference/search — POST /search, authentication via x-api-key.
- Firecrawl: https://docs.firecrawl.dev/api-reference/endpoint/scrape — POST /v2/scrape, Bearer key. Uses basic proxy, Web Bot Auth/robots compliance, no cache storage, no browser actions, no paywall workaround.
- FMP: https://site.financialmodelingprep.com/developer/docs/quickstart and https://site.financialmodelingprep.com/developer/docs/stable/commodities-quote — stable quote endpoint, apikey parameter (never logged).
- Waldo: https://www.waldo.fyi/changelog/public-rest-api-early-access. API access is independently provisioned; its Nov 2026 changelog states new account agent API access starts on the Adveron waitlist. Deferred; the existing open-source signal collector remains independent. Do not assume the chat trial is an API entitlement.

## Fail closed and cost controls

- One execution selects up to ten digest-eligible recent events with no primary record, using stable event IDs and evidence revisions and round-robin theatre diversity. Rejects stale or degraded snapshots; skips all requests if a valid editorial hold exists or hold configuration is invalid.
- Exa returns at most five candidate public-record URLs from an explicit, initially small domain list; one Firecrawl fetch per selected event at most. No arbitrary domains, URLs with credentials or token query parameters, non-HTTPS candidates, or forwarded credential redirects. Source metadata must match exact selected URL; partial, mismatched or short body is rejected. Firecrawl content remains in memory only; a hash is not evidence of an isolated article. Every success is explicitly `retrieved_review_required`.
- Each run has at most ten Exa requests, ten Firecrawl requests and one optional FMP quote request. A provider error opens the evidence circuit; no retries. At one scheduled run/day this is a maximum of about 300 Exa + 300 Firecrawl requests per 30 days; these are **request counts**, not confirmed billed credits or cost. Manual live reruns add requests. This is not a persistent daily/monthly spend ledger; configure provider-enforced budgets before enabling and do not enable autorecharge for the trial. The configured workflow has no write token and no changes to the published data files.
- The report never establishes an independent source, adds a primary record, changes evidence labels, feeds an AI model or alters countries, scenarios, alerts, market quotes, or feed freshness. Source-family validation, event/date matching and editorial review remain necessary. Arabic/Persian/Turkish/French candidate retrieval cannot count as independent confirmation automatically.
- No page body is committed to Git; no vendor errors or secrets are printed. The design rejects unknown query-bearing URLs rather than widening permission. Additional primary-record domains/ID query parameters require explicit public-source validation and a code review.

## Validation / next release

Run locally from repo root:
```sh
python -m unittest discover -s scripts -p test_connector_shadow.py
python scripts/connector_shadow.py --feed data/feed.json --output /tmp/connector-plan.json
```

Audit 30 selected events over five or more theatres against a frozen baseline before enabling production use. Verify source/date accuracy, event match, deduplication, article boundaries (including infinite-scroll and duplicate body), language and attribution. Confirm separate developer account usage. Compare the existing top-ten evidence-quality metric separately: no shadow retrieval satisfies its editorial gate. Do not automate publishing until zero observed false independent confirmations, zero accepted adjacent-story contamination and appropriate editorial review. A subsequent reviewed change can integrate eligible references through the existing source-version/hold-aware evidence pipeline; the current implementation is deliberately native but shadow-only.

## Operational rollback

Set `MENA_CONNECTOR_SHADOW_ENABLED=false`, remove provider credentials if desired, and disable this isolated workflow. The existing Worker, RSS/headline schedules and risk engine continue unchanged.
