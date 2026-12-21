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
| "What do you want to watch?" first-visit chooser | On-demand **Views** menu with saved views | Added |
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

[World Monitor’s collection documentation](https://www.worldmonitor.app/docs/data-sources/news-and-feed-aggregation.md)
describes a 900-second digest cache and a 3,600-second healthy-feed cache. Cache lifetimes alone cannot establish
time to publication. The [News desk review](NEWS-DESK.md) separates feed reach, article selection and coverage.

| Layer | MENA Monitor |
|---|---|
| Live headlines | Worker checks the 39-feed fast catalog on a three-minute cycle, with backoff on failures |
| Full collection | Worker dispatches the scheduled job every 15 minutes, with an hourly GitHub fallback |
| AI note per story | Two batches of up to eight per run, reused only for matching evidence and prompt inputs |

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
