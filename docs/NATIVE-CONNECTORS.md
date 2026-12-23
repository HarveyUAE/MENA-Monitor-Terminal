# Native connector shadow backend

Exa is the only discovery provider. **Every candidate is an unverified lead. It provides no corroboration and is not production-ready evidence.** The collector never opens candidate pages or requests article content. The workflow does not pass a Firecrawl secret, and the collector ignores any leftover key.

The scheduled headline collector and Cloudflare Worker remain the production sources of truth. This standalone job uses direct REST calls without ChatGPT, MCP, browser sessions or a new datastore. It cannot add primary records, update evidence labels, feed a model, publish prices or change feed freshness.

## Review and configuration

- The job runs only on main with read-only repository contents permission. Manual dispatch defaults to **plan**, which makes zero provider calls even with credentials. The existing 05:47 UTC schedule skips the job unless the repository variable `MENA_CONNECTOR_SHADOW_ENABLED` equals `true`. Live requests require both that flag and live mode. Leave the flag off during review.
- Discovery requires the standalone `EXA_API_KEY` Actions secret. ChatGPT access does not supply an API key. A missing or blank key on an otherwise eligible live run gives `exa_key_missing` and zero requests, including FMP. Never put keys in code, logs or chat.
- The separate market probe requires `MENA_FMP_SHADOW_ENABLED=true` and `FMP_API_KEY` in addition to the live gate. It checks one Brent futures quote without publishing the price, verifying a contract month or replacing EIA spot data. Waldo remains deferred.
- Before any separately approved live trial, verify account access, automated use rights, permission to retain public URLs and metadata, billing units and provider-enforced spending limits. Keep auto-recharge off. See [Exa search](https://exa.ai/docs/reference/search) and [FMP commodity quotes](https://site.financialmodelingprep.com/developer/docs/stable/commodities-quote).

## Request limits and failure handling

Stale or degraded snapshots, active editorial holds and invalid hold configuration block all requests. The collector selects up to ten recent digest-eligible events without primary records, deduplicating by event ID and rotating across theatres.

Each event permits one Exa search using the event title, publication window and reviewed domain list. At most five results are considered per event. Only HTTPS record URLs on exact approved hosts pass, with no embedded credentials and only approved record identifier queries. Provider redirects are blocked. A search failure opens the circuit (`circuit_open`), stopping further requests including the optional probe. There are no retries.

The run budget is ten Exa searches and at most one separate FMP request. Thirty scheduled runs allow up to 300 searches and 30 optional quote requests. Manual live runs add to these counts. Billing may differ from request counts. There is no persistent spend ledger.

## Artifact and validation

Treat the one-day Actions artifact as public. Schema version 2 reports discovery attempts in `requests.exa` and probe attempts in `fmp.requests`. Plan rows contain event ID, evidence revision and theatre. Live event rows use `unverified_discovery`, `no_candidate` or `provider_error`. Each candidate carries its URL, provider-reported date and precision, `status: unverified_discovery`, `corroboration: false` and `productionReady: false`. A missing date stays unknown. There is no scrape result, article hash, body, title, snippet, raw response, provider error text, secret or numerical quote. The workflow writes only a temporary report with `productionWrites: false`.

Run offline from the repository root with the default plan mode.

```sh
python -m unittest discover -s scripts -p test_connector_shadow.py
python scripts/connector_shadow.py --feed data/feed.json --output /tmp/connector-plan.json
```

Before considering production integration, audit 30 selected events across at least five theatres against a frozen baseline. Independently check source family, event and date match, duplication, article boundaries, language and attribution. Compare the existing top-ten evidence-quality metric separately. Require editorial review, zero observed false independent confirmations and zero accepted adjacent-story contamination. Any integration needs a separate reviewed change respecting evidence versions and holds.

## Rollback

Setting `MENA_CONNECTOR_SHADOW_ENABLED=false` disables all provider calls and skips scheduled jobs. The existing Worker, headline schedules and risk engine continue unchanged.
