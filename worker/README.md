# MENA desk edge worker

One free Cloudflare Worker that does four jobs for the terminal:

| Job | Route | Needs |
|---|---|---|
| Runs the headline and situation refreshes every 15 minutes, because GitHub's own scheduler skips many runs | cron | `GITHUB_TOKEN` |
| Live **Ask the desk** on the public site, answered by Gemini and streamed | `POST /ask` | `GEMINI_API_KEY` |
| Live headlines between the 15-minute full checks: ~30 fast feeds, filtered like the main wire, cached 150 seconds; failing feeds rest 5 to 60 minutes | `/wire` | nothing |
| Flight data for the map without the public relay | `/adsb/...` | nothing |
| Satellite fire detections layer | `/firms` | `FIRMS_MAP_KEY` (optional) |
| Internet outages layer | `/outages` | `RADAR_TOKEN` (optional) |

Keys live only in the Worker's secrets. The browser never sees them. Each optional route answers `501` until its key is set, and the map hides that layer.

## Automatic deploys

Add two repository secrets on GitHub (**Settings → Secrets and variables → Actions**): `CLOUDFLARE_API_TOKEN` (Cloudflare → My Profile → API Tokens → Create Token → **Edit Cloudflare Workers** template) and `CLOUDFLARE_ACCOUNT_ID` (shown on the right of Workers & Pages). From then on, every change to `worker/` on `main` is tested and deployed by `.github/workflows/deploy-worker.yml`. The workflow checks the deployed commit revision and that the site's origin can access a recent `/wire` result. If either deployment credential is missing, the workflow reports the missing secret. The worker's own secrets stay in Cloudflare.

## Deploy from the Cloudflare dashboard (about 10 minutes)

1. Sign in at **dash.cloudflare.com** (a free account is enough). Open **Workers & Pages → Create → Create Worker**, name it `mena-desk`, and click **Deploy**.
2. Click **Edit code**, replace everything with the contents of [`src/index.js`](src/index.js), and click **Deploy**.
3. Open the Worker's **Settings → Variables and Secrets**:
   - Add a **Text** variable `ALLOWED_ORIGIN` = `https://harveyuae.github.io`.
   - Add **Secret** `GEMINI_API_KEY`: a Google AI Studio key created **for this worker only**. Do not reuse the key in the GitHub Actions secrets: `/ask` is public, and abuse of it would otherwise use up the quota that the scheduled drafts depend on. Set a hard daily quota or budget cap on the worker's key in Google AI Studio or Cloud Console.
   - Add **Secret** `GITHUB_TOKEN`: on GitHub, go to **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**. Choose **Only select repositories → MENA-Monitor-Terminal**, then under **Repository permissions** set **Actions** to **Read and write**. Nothing else is needed.
   - Optional **Secret** `TURNSTILE_SECRET`: turns on a Cloudflare Turnstile check for `/ask`. It is off when unset. Once set, the worker rejects any `/ask` call without a valid `turnstile` token in the JSON body, so enable it only after the page sends one.
   - Optional **Secret** `MENA_HELD_NEWS_URLS`: the same JSON array of held article URLs as the GitHub secret of that name. `/wire` hides those URLs. A value that is not valid makes `/wire` answer `503` rather than show held items.
   - Optional **Secret** `FIRMS_MAP_KEY`: request a free map key at **firms.modaps.eosdis.nasa.gov/api/map_key** (it arrives by email).
   - Optional **Secret** `RADAR_TOKEN`: in Cloudflare, go to **My Profile → API Tokens → Create Token → Create Custom Token** and add the **Radar: Read** permission.
4. Open **Settings → Triggers → Cron Triggers**, add `*/15 * * * *`, and save.
5. Open `https://mena-desk.<your-subdomain>.workers.dev/health` in a browser. It lists which features are on, for example `{"ok":true,"ask":true,"firms":true,"outages":true,"refresh":true}`.
6. Put that Worker address in `index.html`: `<meta name="mena-worker" content="https://mena-desk.<your-subdomain>.workers.dev">`.

Or, with Node installed: `cd worker && npx wrangler deploy`, then `npx wrangler secret put GEMINI_API_KEY` (and the others). `wrangler.toml` already sets the cron and variables.

## Limits and safeguards

- `/ask` accepts only the page's own grounded prompt (it must start with the desk preamble, at most 60,000 characters), from the site's origin, at most 3 questions a minute and 20 a day per visitor, and at most `ASK_DAILY_CAP` (default 300) a day across all visitors. Answers are capped at 6,000 tokens. The per-visitor and global counters live in the data centre's edge cache, so they are per location and best effort. Optional hardening, all degrading safely when absent: a rate-limit binding `ASK_LIMIT` and a KV namespace `ASK_KV` for a shared cap (both shown commented out in `wrangler.toml`), and Turnstile via `TURNSTILE_SECRET`. The real backstop is the quota cap on the worker's own Gemini key.
- `/adsb/point/:lat/:lon/:nm` rounds latitude and longitude to 0.1 degree and the radius to 50, 100, 150, 200 or 250 nautical miles, so nearby requests share one cached copy. Each data centre also makes at most 30 distinct point calls to adsb.lol per hour and answers `429` (or the last good copy) beyond that. The map itself does not use this route.
- `/health` reports `lastDispatch` (`at`, `ok`, `failed`, `total`) for the most recent cron run, so an expired `GITHUB_TOKEN` shows up as `ok: false`. It holds no secrets. It is per data centre and best effort, and is `null` until a cron run has been seen there.
- Aircraft routes keep a last good copy for 2 hours. adsb.lol allows about 500 requests a day per address, so fresh copies are cached for 3 minutes (`mil`), 10 minutes (`emg`, the three emergency squawks merged into one call) and 5 minutes (`point`). If adsb.lol fails or rate-limits (429), the worker serves that copy with `stale: true` and `fetchedAt`, and rests that target for 60 seconds after a 429. `/health` reports `adsb` and `adsbLastGoodAgeS` (null when no copy is held) next to `firms` and `outages`.
- GET routes also accept `http://localhost:*` and `http://127.0.0.1:*` origins for local development; `/ask` stays locked to `ALLOWED_ORIGIN`.
- Aircraft responses are cached at the edge for 30–60 seconds, fires for 30 minutes and outages for 15 minutes, which keeps usage well inside the free plan (100,000 requests a day).
- The origin check stops casual use from other websites but is not a security boundary; the rate limits, the daily cap and the prompt check limit how far the Gemini key can be used as a general chatbot, which is why it must be a separate, quota-capped key.

## Test

`node --test worker/test.mjs` runs the routes against stand-in services (no network or keys).
