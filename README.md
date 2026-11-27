# MENA Risk Terminal

**Live site:** [harveyuae.github.io/MENA-Monitor-Terminal](https://harveyuae.github.io/MENA-Monitor-Terminal/)

Geopolitical and market risk across 20 MENA economies and 16 active theatres — live headlines, maritime chokepoints, ICD-203 probabilistic scenarios, 20-country risk scorecards, analyst disagreements, Gulf markets, regulatory wires, and a 4-screen live TV watch wall in one zero-build web application.

## How it stays fresh

| Layer | What | How often | How |
|---|---|---|---|
| Headlines | ~40 public news feeds (Bloomberg, BBC, FT, France 24, Al Jazeera, The National, EnterpriseAM, AGBI, Al-Monitor, Reuters & AP via Google News, shipping & energy wires), filtered to MENA, de-duplicated, clustered and Admiralty-graded | Every 15 minutes (`:07, :22, :37, :52`) | GitHub Actions runs [`scripts/fetch_feeds.py`](scripts/fetch_feeds.py) and commits `data/feed.json` |
| Desk analysis | Daily brief, scenarios & probabilities, 20/20 country scores & profiles, 16/16 theatre contexts, chokepoint status ladder, Gulf markets, fiscal breakevens | Every 2 hours in Gulf business hours (07:00–19:00), every 6 hours overnight | Research runs sync `data/desk.json` via [`scripts/sync_desk.py`](scripts/sync_desk.py) without clobbering newer enrichment |
| Live TV | 13 regional and business broadcasters | Live | Direct HLS (`.m3u8`) streams by default (works in restricted Workspace networks), with optional privacy-enhanced YouTube fallback and broadcaster direct links |

The browser polls `data/feed.json`, `data/desk.json`, and `data/tv.json` every 5 minutes when the tab is visible, refreshes immediately on tab focus if stale, and includes a manual **Check now** button in the freshness bar.

## Key capabilities

- **Command centre**: Market tape with interactive chart cards (rebase, CSV/PNG export), interactive MENA risk map, live alert rules (with local rules + browser notifications), 7-day risk calendar (`.ics` export), chokepoint status ladder, 60-second BLUF morning read, and customizable grid layout.
- **20-country risk scorecards & deep links**: All 20 MENA economies scored across 6 weighted dimensions (political, security, macro, FX, energy, credit) with radar charts, country comparisons, PDF one-pagers, and shareable `#country/<ISO2>` URLs.
- **16-theatre context**: Actors, redlines, leverage, dated analyst disagreements, and desk views across Hormuz, Iran, Red Sea, Levant, Gulf markets, Iraq, Lebanon, Sudan, Syria, OPEC+, Turkey, Horn of Africa, Libya, Eastern Med gas, Nile/GERD, and Maghreb.
- **Workspace-safe Live TV wall**: 4-slot multi-viewer running direct CORS-enabled broadcaster HLS streams (`hls.js` / native Safari) plus YouTube toggle and direct broadcaster website links.

## Files

- `index.html` — single-file zero-build dashboard
- `data/feed.json` — automated headlines (rolling 72-hour window)
- `data/desk.json` — structured desk assessment, scorecards, scenarios, theatre contexts, profiles, and markets
- `data/tv.json` — broadcaster HLS stream URLs and YouTube live IDs
- `mena-geo.json` — map geometry
- `scripts/fetch_feeds.py` — RSS headline collector & TV channel refresher (Python standard library only)
- `scripts/sync_desk.py` — timestamp- and coverage-preserving `desk.json` synchroniser

## Standards & disclaimer

Analysis draws exclusively on cited public sources and uses ICD 203 words of estimative probability and NATO Admiralty-style source reliability / information credibility grades. Automated feeds aggregated via Google News are capped at `C3` unless from a recognised wire. Nothing in this terminal constitutes credit ratings or investment advice.
