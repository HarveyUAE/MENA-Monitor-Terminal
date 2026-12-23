# Native connector shadow backend

The job looks for official statements about events that have no primary record. It reads free official feeds first, then asks Exa only about the events they did not match. **Every match is an unverified lead. It provides no corroboration and is not production-ready evidence.** The collector never opens candidate pages or requests article content. The workflow does not pass a Firecrawl secret, and the collector ignores any leftover key.

The scheduled headline collector and Cloudflare Worker remain the production sources of truth. This standalone job uses direct REST calls without ChatGPT, MCP, browser sessions or a new datastore. It cannot add primary records, update evidence labels, feed a model, publish prices or change feed freshness.

## Why free feeds come first

The first live run (23 December 2026, ten Exa searches) returned 47 candidates for 38 distinct pages. 40 came from the Saudi Press Agency, which this site classes as state media, not an official record. Most pages covered a different story: the search always returns its nearest pages, and nothing compared their titles with the event. Several events, such as a cattle raid in South Sudan, had no plausible publisher on the approved list.

A replay of that run through the matcher below keeps three candidates, covering two of the ten events. 25 were not in English and 19 did not match. Six free searches over the same feed snapshot matched five of 132 eligible events, including both of those two. At least one rejected Arabic page did concern its event, so the English rule costs some recall. This is one snapshot. The scorecard repeats the comparison daily.

## Matching

[`official_matches.py`](../scripts/official_matches.py) searches the Saudi, Emirati and Kuwaiti state agencies, the UAE and Qatari foreign ministries and US Central Command through the Google News route the headline collector already uses. A record matches when all of these hold.

- It is in English and has a date from 36 hours before the event's first report to 24 hours after its latest.
- At least 70% of its significant words, and at least five, appear in one of the event's own headlines.
- Its leading word, normally the speaker, is in that headline. A condemnation by another government is another statement.
- The site's existing conflict check finds no contradiction.

Matches from agencies are labelled `state`. Those from ministries and US Central Command are labelled `official`. The strict rule misses differently worded releases.

## Review and configuration

- The job runs only on main with read-only repository contents permission. Manual dispatch defaults to **plan**, which makes zero provider calls even with credentials. The existing 05:47 UTC schedule skips the job unless the repository variable `MENA_CONNECTOR_SHADOW_ENABLED` equals `true`. Live requests require both that flag and live mode. The flag was turned on after the first live run on 23 December 2026.
- Discovery requires the standalone `EXA_API_KEY` Actions secret. ChatGPT access does not supply an API key. A missing or blank key on an otherwise eligible live run gives `exa_key_missing`. The free feeds still run, with zero Exa and FMP requests. Removing the secret is how to stop paying for Exa while keeping the rest. Never put keys in code, logs or chat.
- The separate market probe requires `MENA_FMP_SHADOW_ENABLED=true` and `FMP_API_KEY` in addition to the live gate. It checks one Brent futures quote without publishing the price, verifying a contract month or replacing EIA spot data. Waldo remains deferred.
- Before any separately approved live trial, verify account access, automated use rights, permission to retain public URLs and metadata, billing units and provider-enforced spending limits. Keep auto-recharge off. See [Exa search](https://exa.ai/docs/reference/search) and [FMP commodity quotes](https://site.financialmodelingprep.com/developer/docs/stable/commodities-quote).

## Request limits and failure handling

Stale or degraded snapshots, active editorial holds and invalid hold configuration block all requests. The collector selects up to ten recent digest-eligible events without primary records, deduplicating by event ID and rotating across theatres.

If any free feed cannot be read, the run reports `baseline_incomplete` and makes no Exa request. Otherwise each remaining event permits one Exa search using the event title, publication window and reviewed domain list. At most five results are considered per event, and each must pass the same matcher. Rejections are counted by reason. Only HTTPS record URLs on exact approved hosts pass, with no embedded credentials and only approved record identifier queries. Provider redirects are blocked. A search failure opens the circuit (`circuit_open`), stopping further requests including the optional probe. There are no retries.

The run budget is ten Exa searches and at most one separate FMP request. Thirty scheduled runs allow up to 300 searches and 30 optional quote requests. Manual live runs add to these counts. Billing may differ from request counts. There is no persistent spend ledger.

## Artifact and validation

Treat the one-day Actions artifact as public. Schema version 3 reports free matches in `officialFeeds`, Exa attempts in `requests.exa` and probe attempts in `fmp.requests`. Plan rows contain event ID, evidence revision and theatre. Live event rows use `unverified_discovery`, `no_candidate` or `provider_error`. Each candidate carries its URL, provider-reported date and precision, `status: unverified_discovery`, `corroboration: false` and `productionReady: false`. A result without a date is rejected, because it cannot be tied to the event. Free matches include the public headline and link. For Exa there is no scrape result, article hash, body, title, snippet, raw response, provider error text, secret or numerical quote. The workflow writes only a temporary report with `productionWrites: false`.

A second artifact, `connector-scorecard`, is kept for 90 days. It holds the free matches in full. For Exa it holds counts and the IDs of events it added, so open those pages from the one-day artifact before it expires. The same figures appear on the run page.

Run offline from the repository root with the default plan mode.

```sh
python -m unittest discover -s scripts -p test_connector_shadow.py
python -m unittest discover -s scripts -p test_official_matches.py
python scripts/connector_shadow.py --feed data/feed.json --output /tmp/connector-plan.json
```

### Decision after 30 Exa events

Three complete daily runs normally cover 30 Exa searches. Then:

- If Exa added no correct event, remove the `EXA_API_KEY` secret.
- If the free matches are all correct on manual review, propose showing them in the story reader as an official or state statement. Keep them out of evidence counts.

Before considering production integration, audit 30 selected events across at least five theatres against a frozen baseline. Independently check source family, event and date match, duplication, article boundaries, language and attribution. Compare the existing top-ten evidence-quality metric separately. Require editorial review, zero observed false independent confirmations and zero accepted adjacent-story contamination. Any integration needs a separate reviewed change respecting evidence versions and holds.

## Rollback

Setting `MENA_CONNECTOR_SHADOW_ENABLED=false` disables all provider calls and skips scheduled jobs. The existing Worker, headline schedules and risk engine continue unchanged.
