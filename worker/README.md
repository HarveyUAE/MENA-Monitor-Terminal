# MENA desk edge worker

Production uses the Worker and one SQLite-backed NewsWire Durable Object. Deploy with Wrangler or the repository workflow to apply the binding and migration. The dashboard-only setup below uses the older per-location cache.

Every three minutes the scheduler wakes the same collector for all regions. It saves feed validators, retry deadlines and the accepted edition together. Concurrent readers share one run. Reads can also trigger refresh after 150 seconds. The edge caches stable results for 30 seconds. A failed collection keeps the previous edition for up to 15 minutes from generation, then returns 503. Check /wire collection.sequence, attemptedReachable and stale alongside the original generatedAt. A sequence counts attempts, including unsuccessful ones.

Worker routes

| Job | Route | Needs |
|---|---|---|
| Runs the headline and situation refreshes every 15 minutes, because GitHub's own scheduler skips many runs | cron | `GITHUB_TOKEN` |
| Live **Ask the desk** on the public site, answered by OpenAI, then Gemini, and streamed | `POST /ask` | `OPENAI_API_KEY` or `GEMINI_API_KEY` |
| Live headlines between the 15-minute full checks: 39 fast feeds, filtered like the main wire, shared across regions; failing feeds rest 5 to 60 minutes | `/wire` | NEWS_WIRE in production |
| Flight data for the map without the public relay | `/adsb/...` | nothing |
| Satellite fire detections layer | `/firms` | `FIRMS_MAP_KEY` (optional) |
| Internet outages layer | `/outages` | `RADAR_TOKEN` (optional) |

Keys live only in the Worker's secrets. The browser never sees them. Each optional route answers `501` until its key is set, and the map hides that layer.

### Reading news coverage

The fast path adds local reporting from Radio Dabanga, Kurdistan24, Naharnet, Saudi Gazette, Libya Herald, Hurriyet Daily News and Enab Baladi. There are up to 39 feed requests and one request for the scheduled snapshot. This leaves ten requests for redirects under the 50-subrequest budget. The six parallel readers share a 9.5-second deadline.

On `/wire`, `sources.reachable` counts direct feeds that responded successfully, including empty feeds. `contributingFeeds` counts those returning at least one eligible report. `eligible` counts the combined, deduplicated reports before the display cap. When `omitted` is positive, the 250-row edition retains the most recent report per publisher, then fills the remaining slots by recency. Google News distribution of the same publisher gets no extra slot. Editorial holds are applied after selection. A new edition with only fallback reports appears as degraded in `/health`.

## If the Worker stops

`.github/workflows/backup-schedule.yml` stands in. Every headline run that the Worker starts leaves one check behind (`.github/workflows/backup-watch.yml`), which waits for 17 minutes and then asks `/health` whether the Worker started the next run. If not, it starts the backup, three to four minutes after the missed run. The backup also asks the Worker on its own timer and after every run that GitHub's own schedule starts, but those can be hours apart.

The wait needs one setting, which only the owner of the repository can make: **Settings → Environments → New environment** (open it if it is already listed), name `backup-watch`, with a **Wait timer** of 17 minutes. It holds the check without a runner. Without it the check runs at once and sees nothing; the staleness check then raises an alert. GitHub offers wait timers on its free plan for public repositories only.

The backup starts what `dispatchRefresh` would have started, asks for the owner's alerts and for the staleness check (which opens the alert and sends the email), and repeats each quarter hour until the Worker is back. If the Worker still answers and only its timer has stopped, that email comes about an hour after its last start. After a day in a row it waits for GitHub's schedule to start it again. It needs neither the Worker nor its `GITHUB_TOKEN`. Live headlines from `/wire` and Ask AI do depend on the Worker and are not replaced.

To test it, run **Deploy edge worker** from the Actions tab with `pause_minutes` at 30, a few minutes before a quarter hour. During the pause the Worker starts no refresh job, and `/health` answers 503 to everything but the site's pages. The backup takes over three to four minutes after the first missed run, and asks for the staleness check, which raises the alert. Readers notice nothing. The pause ends by itself on the last quarter hour in that time. An ordinary deploy ends it early; a failed check after the deploy does not.

## Automatic deploys

Add two repository secrets on GitHub (**Settings → Secrets and variables → Actions**): `CLOUDFLARE_API_TOKEN` (Cloudflare → My Profile → API Tokens → Create Token → **Edit Cloudflare Workers** template) and `CLOUDFLARE_ACCOUNT_ID` (shown on the right of Workers & Pages). From then on, every change to `worker/` on `main` is tested and deployed by `.github/workflows/deploy-worker.yml`. The workflow checks the deployed commit revision and that the site's origin can access a recent `/wire` result and query `/wire/search`. If either deployment credential is missing, the workflow reports the missing secret. The worker's own secrets stay in Cloudflare.

## Deploy from the Cloudflare dashboard (about 10 minutes)

1. Sign in at **dash.cloudflare.com** (a free account is enough). Open **Workers & Pages → Create → Create Worker**, name it `mena-desk`, and click **Deploy**.
2. The Worker is several files (`src/`), so its code cannot be pasted into the dashboard editor. Run `cd worker && npx wrangler deploy`, or let the repository workflow deploy it.
3. Open the Worker's **Settings → Variables and Secrets**:
   - Add a **Text** variable `ALLOWED_ORIGIN` = `https://harveyuae.github.io`.
   - Add **Secret** `OPENAI_API_KEY`: an OpenAI key created **for this worker only**, in a project with its own monthly limit. It is asked first; Gemini answers when it fails.
   - Add **Secret** `GEMINI_API_KEY`: a Google AI Studio key created **for this worker only**. Do not reuse the key in the GitHub Actions secrets: `/ask` is public, and abuse of it would otherwise use up the quota that the scheduled drafts depend on. Set a hard daily quota or budget cap on the worker's key in Google AI Studio or Cloud Console.
   - Add **Secret** `GITHUB_TOKEN`: on GitHub, go to **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**. Choose **Only select repositories → MENA-Monitor-Terminal**, then under **Repository permissions** set **Actions** to **Read and write**. Nothing else is needed.
   - Optional **Secret** `TURNSTILE_SECRET`: turns on a Cloudflare Turnstile check for `/ask`. It is off when unset, and `/ask` then behaves exactly as before. See "Turn on Turnstile" below for the order of the steps.
   - Optional **Secret** `MENA_HELD_NEWS_URLS`: the same JSON array of held article URLs as the GitHub secret of that name. `/wire` and `/wire/search` hide those URLs, and other copies of the same headline while the held row is in the same result. To hold a story that arrived through Google News for good, list the publisher's own link as well. A value that is not valid makes `/wire` answer `503` rather than show held items.
   - Optional **Secret** `FIRMS_MAP_KEY`: request a free map key at **firms.modaps.eosdis.nasa.gov/api/map_key** (it arrives by email).
   - Optional **Secret** `RADAR_TOKEN`: in Cloudflare, go to **My Profile → API Tokens → Create Token → Create Custom Token** and add the **Radar: Read** permission.
4. `wrangler.toml` sets the cron trigger (`*/3 * * * *`: headlines are collected every three minutes, and workflows start on the quarter hour).
5. Open `https://mena-desk.<your-subdomain>.workers.dev/health` in a browser. It lists which features are on, for example `{"ok":true,"ask":true,"firms":true,"outages":true,"refresh":true}`.
6. Put that Worker address in `index.html`: `<meta name="mena-worker" content="https://mena-desk.<your-subdomain>.workers.dev">`.

Secrets can also be set with `npx wrangler secret put GEMINI_API_KEY` (and the others). `wrangler.toml` already sets the cron and variables.

## Logs and traces

Workers Logs holds one JSON object per event, so it can be filtered by field: `wire` (each collection: accepted, reports, direct, failed, ms), `ask` (mode, status, firstByteMs, contextChars), `ask_refused` (limit), and the failures `ask_quota_failed`, `dispatch_failed`, `route_failed`, `aircraft_stale`, `aircraft_failed`, `wire_refresh_failed` and `history_write_failed`. No event holds an address, a question or a key. Traces are on for one request in ten.

## Limits and safeguards

- `/ask` takes structured input only, from the site's origin: `{mode: "ask", context, question}` (context at most 60,000 characters, question at most 1,000) or `{mode: "panel", records}` (4 or 5 records with a title, source and snippet of at most 400, 200 and 400 characters). The system prompts are held in the worker; a `prompt`, `system`, `messages` or `model` field from the browser is ignored or refused, so a caller cannot turn the endpoint into a general chatbot. A test keeps the worker's copy identical to the one in `index.html` that Claude Desktop and the copy-a-prompt path use. Also at most 3 questions a minute and 20 a day per visitor, and at most `ASK_DAILY_CAP` (default 300) a day across all visitors. Answers are capped at 6,000 tokens. The counts live in one Durable Object (`src/quota.js`), so every data centre shares them and parallel questions cannot share the last place. It stores a hash of the address with a salt that is replaced each day, never the address itself, and counts an IPv6 /64 as one visitor. If that object is unreachable the older per data centre counters apply, plus a cap of 40 a day held in memory by each running copy of the worker, because the edge cache stores nothing on `*.workers.dev`. A `429` names the limit reached (`minute`, `day` or `site`), and `/health` shows `askToday` (`used`, `cap`). Bodies over 256 KB are refused unread. Optional hardening, all degrading safely when absent: a rate-limit binding `ASK_LIMIT` and Turnstile via `TURNSTILE_SECRET`. The real backstop is the quota cap on the worker's own Gemini key.
- `/adsb/point/:lat/:lon/:nm` rounds latitude and longitude to 0.1 degree and the radius to 50, 100, 150, 200 or 250 nautical miles, so nearby requests share one cached copy. Each data centre also makes at most 30 distinct point calls to adsb.lol per hour and answers `429` (or the last good copy) beyond that. The map itself does not use this route.
- `/health` reports `lastDispatch` (`at`, `ok`, `failed`, `total`) for the most recent cron run, so an expired `GITHUB_TOKEN` shows up as `ok: false`. It holds no secrets. It is one shared record, and is `null` until the first cron run.
- Aircraft routes keep a last good copy for 2 hours. adsb.lol allows about 500 requests a day per address, so fresh copies are cached for 3 minutes (`mil`), 10 minutes (`emg`, the three emergency squawks merged into one call) and 5 minutes (`point`). If adsb.lol fails or rate-limits (429), the worker serves that copy with `stale: true` and `fetchedAt`, and rests that target for 60 seconds after a 429. `/health` reports `adsb` and `adsbLastGoodAgeS` (null when no copy is held) next to `firms` and `outages`.
- GET routes also accept `http://localhost:*` and `http://127.0.0.1:*` origins for local development; `/ask` stays locked to `ALLOWED_ORIGIN`.
- Fires are cached for 30 minutes and outages for 15 minutes, which keeps usage well inside the free plan (100,000 requests a day).
- The origin check stops casual use from other websites but is not a security boundary; the rate limits, the daily cap and the prompt check limit how far the Gemini key can be used as a general chatbot, which is why it must be a separate, quota-capped key.

## Turn on Turnstile (optional, owner action)

Turnstile is off by default. To turn it on, in this order:

1. In Cloudflare go to **Turnstile → Add widget**, choose the hostname `harveyuae.github.io`, and keep the widget mode **Managed**. Cloudflare shows a **site key** (public) and a **secret key** (private).
2. Put the site key in `index.html`: `<meta name="mena-turnstile" content="YOUR_SITE_KEY">` and publish the page. The page then attaches a Turnstile token to every question. The worker ignores the token while the secret is not set, so this step is safe on its own.
3. In the Worker's **Settings → Variables and Secrets** add the **Secret** `TURNSTILE_SECRET` with the secret key (or `npx wrangler secret put TURNSTILE_SECRET`). From then on `/ask` rejects a call without a valid token and fails closed if Cloudflare cannot be reached.

To turn it off again, delete the secret. Never put the secret key in the repository. The site key is public and is meant to be in the page.

## Test

`node --test worker/test.mjs` runs the routes against stand-in services (no network or keys).

### Headline history

GET `/wire/search?q=confidence%20vote` searches the last seven days of accepted live headlines. All terms must appear in the title. Queries accept 3–100 characters and up to eight terms. Each visitor gets 10 searches a minute and 60 a day, and search stops for the day (UTC) after reading 2 million rows, so it cannot spend the free plan's daily allowance that the collector and the question counts also use; both answer `429`. Results include up to 50 distinct URLs with the latest matching wording. Results are ordered by publication time. The archive keeps seven days of observations in UTC hours and excludes per-feed cached copies. Current URL holds apply at read time. On every accepted edition, the Worker indexes direct reports before the 250-row display limit plus the last 24 hours of published headlines from a fresh scheduled snapshot. The snapshot must be at most 30 minutes old and neither retained nor curated-only. Search uses the same download as recovery. These extra rows never raise live source counts. Coverage accumulates from deployment without historical backfill.
