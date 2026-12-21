# worldmonitor.app comparison

A side-by-side of the interface features seen on the live worldmonitor.app dashboard (desktop and iPhone-size,
observed 13 December 2026) against this site. Only interface patterns are compared. The data behind them is a
different product (worldwide versus MENA) and is covered under "Not adopted".

| worldmonitor.app | MENA Monitor | Status |
|---|---|---|
| Time-range bar on the map (1H to 7D) | Segmented 1H, 6H, 24H, 48H, 72H, 7D bar on the map; drives the existing window and the URL hash | Added |
| 2D / 3D globe toggle | 2D / 3D toggle (MapLibre 5, vendored); choice remembered | Added |
| Full-screen map button | Full-screen button in the map controls | Added |
| Layer panel with an (i) explanation per layer | (i) on each layer: native tooltip, click or Enter for inline text | Added |
| Layer toggles, legend, regional presets | Layer groups, legend, presets, "Jump to…" | Already had |
| "What do you want to watch?" first-visit chooser | "Start with a view" dialog, reopenable from **Views** | Added |
| DEFCON-style threat chip | **Peak L5** chip: highest theatre level, names the theatres on hover | Added |
| Cmd/Ctrl-K search | Cmd/Ctrl-K and `/` command bar, with a command language | Already had |
| Footer news-coverage status | Footer line: coverage state, feeds usable, stories | Added |
| Mobile bottom tab bar | Today, Map, Search, Alerts, More (phones only) | Added |
| Workspace tabs ("Main +") | Saved views: name and keep up to eight pages, map views or countries in the Views dialog (stored in the browser, no account) | Added |
| Focus mode | **Focus** button: Today shows only the map and the Gulf in 60 seconds; Esc exits; remembered | Added |
| Rearrangeable panels | Arrange panels: reorder, resize, add, remove, drag; now reachable from **Views** | Already had, surfaced |
| Shareable URL state | Map view, window and preset are in the URL hash | Already had |
| AI world brief with citations | "The Gulf in 60 seconds" and the daily brief, with sources | Already had |
| Country instability index (four component scores) | Six-dimension scorecards for 20 economies: heatmap, radar, comparison, rationale and source per score, history | Exceeds |
| Credibility chips on news items | Admiralty grading, publisher coverage and confirmation states on each item | Already had |

## Refresh cadence (checked 21 December 2026)

worldmonitor.app's documentation says it polls each feed every 5 minutes (2 minutes for breaking news, 10 for
opinion), puts failing feeds on a cool-down, and caches AI classifications for 24 hours and panel summaries for
10 minutes.

| Layer | worldmonitor.app | MENA Monitor |
|---|---|---|
| Live headlines | every 5 min (2 min breaking) | Worker `/wire`: about 30 fast feeds every 3 min, failing feeds rest 5 to 60 min |
| Full collection | same poll | GitHub job every 15 min, dispatched by the Worker cron because GitHub's own scheduler skips runs |
| AI note per story | classifier cached 24 h | Gemini summary, why it matters, theatre and topic, once per story, cached by story and URL (`scripts/story_notes.py`) |

The full collection stays at 15 minutes on purpose. Each run commits about 5 MB of JSON (feed, archive, index),
so a 5-minute cycle would triple repository growth and Pages deploys, and GitHub's cron does not keep a 5-minute
beat. The 3-minute Worker wire already keeps the page ahead of a 5-minute poll.

## Not adopted, by design

- **Worldwide scope:** 63 layer types, about 1,000 feeds, 190-country deep dives. This site is regional; adding
  global layers would dilute it and the sources are not reviewed here.
- **Sibling monitors** (tech, finance, commodity, energy, good news).
- **Pro tier, sign-in, saved cloud layouts, email and Slack briefs, MCP/REST API.**
- **Mission and the Analyst:** not built. They depend on accounts or paid models. Saved views stand in for workspace tabs and live only in the browser.

## Where this site goes further

- Every score and level carries its rationale and source; scenarios use ICD 203 likelihood language.
- Methodology, data-freshness and "where views differ" are first-class views.
- No third-party CDN: the map library is vendored, and the site runs as static files.
