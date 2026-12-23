# Adveron aggregate Trends pilot

## Review boundary

This is an offline evaluation of request accounting and aggregate response quality. The only workflow entry is manual dispatch on main. It checks out with read-only contents permission, runs synthetic tests and uploads one JSON plan for one day. Treat that artifact as public. The job has no credential binding, live option, schedule, repository writes or feed connection. GitHub infrastructure still handles checkout, Python setup and artifact transfer. The plan itself performs no network or credential lookup.

Run from the repository root with Python 3.12 and the standard library.

```sh
python -B scripts/adveron_shadow.py
python -B -m unittest discover -s scripts -p test_adveron_shadow.py
```

The CLI rejects `--live`. The evaluation engine accepts injected dependencies so tests can exercise the full state machine without a provider. There is no installed network transport, key loader, trusted approval source or durable-store verifier. Neither a repository variable, a dispatch input nor the presence of a secret can enable live operation. Even an injected runner is refused inside GitHub Actions. A future live runner requires a separate reviewed change and explicit authorization.

## Fixed contract and scope

The [Adveron OpenAPI description](https://adveron.com/openapi.json) defines two relevant reads. The [scope guide](https://adveron.com/instructions) lists both under `data:read`.

- One free preflight per funded run uses `GET https://api.adveron.com/v1/balance`. Require a zero charge, zero overage debt and at least two spendable credits. Do not export balances.
- Each `GET https://api.adveron.com/v1/discover/trends/interest` costs one credit under the reviewed contract. The candidate query is `q=solar+energy`, `since=7d`, once for `country=AE` and once for `country=SA`. These are fixed evaluation examples pending approval. No user input, feed titles, social data, pagination, enrichment, fallback endpoints or other providers.

Before any live integration, recheck the contract, pricing, workspace cap, key expiry and source rights. Use the existing Data-read credential only in a separately authorized private runner. Never place credentials in arguments, URLs, logs, fixtures or artifacts. A future sender must support only those exact HTTPS GETs, send bearer auth only to the fixed origin, use the repository's public-address protections, reject redirects, disable proxy and client retries, enforce a 20-second deadline and cap response reads at 1,000,000 bytes before parsing. Return only status, all X-Credits-Charged header values and bounded bytes to the engine. Disable HTTP tracing, response caching and raw exception logging. Do not record queries in telemetry.

Default approval denies execution. The trusted runner must independently verify explicit enablement, manual main provenance, source clearance, current eligibility and clear editorial holds. It must supply a fresh UTC attestation (less than 90 minutes old), refusing degraded, stale, missing or malformed upstream status. This module never reads the feed. Neither the pilot nor its metrics can influence publishing, evidence, alerts, risk scores or production data.

Both preflight and each search require a fresh approval and the UTC date of their committed reservation immediately before dispatch. The engine passes an exclusive absolute UTC deadline (Unix seconds) to `send(url, headers, deadline=...)`. It uses the earliest of 20 seconds from the operation check, approval expiry, and 60 seconds before each of pilot expiry, key expiry and the reservation day's UTC midnight.

A separately reviewed sender must check the trusted clock again immediately before any network activity and each request write, including after any pause or connection setup. Refuse a changed UTC date or an elapsed deadline. Bound all setup, writes and response reads by the remaining time without resetting the deadline. Abort on clock uncertainty or timeout. The engine checks again on return and leaves ambiguous slots blocked or pending across restarts, even for an apparent success. Synthetic tests cannot establish real transport enforcement.

## Private ledger prerequisites

The SQLite schema in the module is a contract. Only tests initialize disposable synthetic databases. The collector opens an existing file in read/write mode without creation. Before live operation a separately provisioned verifier must establish all of the following.

1. One authoritative ledger for the pilot across all invocations, key rotations and billing periods. Use a dedicated private single-host persistent local disk with reliable locking and fsync, a trusted UTC clock, encrypted storage, restricted service identity and protected parent directories. Never use a runner temp directory, checkout, artifact, cache, shared network filesystem or a path supplied by a dispatch.
2. Verify the identity of the persistent volume and database against an independently protected inventory, schema and migration version, integrity, and continuity against the last reconciled spend. Refuse replaced files, snapshots rolled back to an older balance, forks, missing history or uncertain durability. Ownership and mode checks alone cannot establish these properties. No automatic recreation or reinitialization.
3. Pin one immutable pilot row with the reviewed pilot ID and UTC epoch start and expiry, at most 30 days apart. Require the actual key expiration separately. Stop at the earlier deadline, with a 60-second safety margin also before UTC midnight. No renewal by changing a runner flag or a key.

The pilot allows **20 lifetime reservations**, **two per UTC day** and at most two searches per run. This is a pilot limit within the stated 100-credit monthly Free workspace cap with auto-recharge off. Other consumers can spend the same workspace balance. A local counter cannot control external users or guarantee a vendor's prices. Confirm the provider-side hard cap separately.

Each slot is one credit. Under SQLite DELETE journaling and FULL synchronization, BEGIN IMMEDIATE serializes the check and insert. A deterministic SHA-256 token covers pilot, UTC date, operation and canonical parameters. The first reservation commits before even the free preflight. Failed preflight therefore conservatively consumes a local slot. No request is sent for an existing slot. A successful search completes its slot only after validation. Any pending or blocked slot stops all new work across days. Crash recovery never frees a slot automatically. The ledger stores no response payloads, account identifiers, credentials or raw queries.

Send the token as Idempotency-Key on metered GETs. Adveron documents a 12-hour replay window for identical arguments. Concurrent reuse or changed arguments can return 409. Failure after execution can release a key, and a crash between charge and recording can permit another charge after lease expiry. Never retry an ambiguous attempt, including after a workflow rerun. No cursor follow-up or automatic backoff requests.

A refusal (including 401, 402, 403, 409 or 429), protocol error, timeout, unexpected charge, invalid response or storage failure stops the run. Respect Retry-After during any later manual review. A pending reservation survives a failed completion write. Reconcile uncertain spend privately before any independently reviewed recovery. No self-reset, top-up or permission escalation.

## Metrics, limitations and acceptance

Reject duplicate JSON fields and nonstandard numeric constants at every depth, including unused metadata. Validate the echoed query and series shape, UTC bucket starts, uniqueness, 0–100 values and partial flags in memory. Count complete and partial buckets separately. The report contains only fixed status labels, safety flags and operational counters. Counts refer to this run. Confirmed credits count validated metered responses only. A reservation without confirmation may still have cost money. Never export provider content, values, individual timestamps, raw headers, errors, identifiers or secrets. Empty series provide no coverage.

The [Adveron terms](https://adveron.com/terms) require lawful use and compliance with underlying source terms. Confirm permission for automated Google Trends retrieval through this intermediary and retention of derived metrics before any live trial. Review [Google's terms](https://policies.google.com/terms) and [Trends data limitations](https://support.google.com/trends/answer/4365533). Search interest is sampled and normalized within a region and window. Low volume may produce zeros. Independent calls have separate scales. A single English term cannot measure multilingual regional demand. These observations are unverified, provide no corroboration and cannot establish event truth.

Offline acceptance covers default denial, socket and DNS isolation, gates, clock boundaries, concurrent reservation, crash persistence, duplicate suppression, malformed responses, billing failures and strict artifact fields. Before any future activation, verify durable restart and rollback detection on the proposed private host, test transport limits without network access and independently review source rights. A separately authorized single-call canary would require a reviewed one-call restriction first. Reconcile billing before widening any trial. Require zero duplicate charges, unexplained costs, leaks or production writes. Stop at expiry regardless of sample size.

## Rollback

Leave live adapters absent. To retire planning, disable the isolated manual workflow. If a future private trial is suspended, deny new approvals, stop its runner and retain the protected ledger for reconciliation. Never delete or reset it to resume. No feed or production rollback is needed.
