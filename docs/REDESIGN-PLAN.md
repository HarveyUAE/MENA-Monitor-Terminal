# Compact terminal redesign — plan

Goal: simple, navigable, compact and Bloomberg-like. One idea per screen, no repeated panels, one row style, one detail pane, and AI where it adds judgment.

## Findings (audit, 16 Dec 2026)

| Area | Finding |
|---|---|
| Navigation | 20 views, 5 dialogs, 32 `<details>`, 9 navigation routes to the same places. Today alone renders 7 news lists and a second 10-panel dashboard. |
| Repetition | Theatre levels shown in 7 places, scenarios in 4, change log in 5, follow topics in 5, source health in 6. |
| Design | 62 font sizes, 18 weights, about 180 hard-coded colours. Three palettes fight (reading.css, compact.css, terminal skin). News rows are 112px and 4 lines with repeated "Quick read" and "Story content" chrome. Teal is used for 25% of all text. |
| News pipeline | 112 feeds, 104 usable. 467 event groups for 580 reports, 413 of them singletons. BBC corroborates itself through its Google News copy. Pakistan condemnations and the G20 announcement are filed as Gulf security. 13 feeds fetch fine but contribute nothing. The UKMTO and OPEC searches are rate-limited first. |
| Data model | Wire stories, open-source signals and Situation events each use a different place list, so they cannot be joined. |
| AI | The AI daily brief (key judgments, implications, watch list) is generated every 6h but never shown. The front end prefers a thin wire brief. AI insights expire silently. `ai-stories.json` is an empty orphan. Most stories have no synthesis. |

## Target information architecture

Five destinations: **Today · News · Map · Analysis · Markets**. Header: Search, Watchlist, More.

- **Today** has 6 blocks: status line (levels, last material change, Brent/LNG/FX) → AI desk note → Gulf briefing → map → What changed → Next and watching.
- **News** has subtabs Stories · Headlines · Timeline (situation) · Open sources (signals) · Live TV.
- **Analysis** has subtabs Scenarios (with exposure) · Risk (theatres, scorecards, countries) · Brief (daily brief and deep dives).
- **Watchlist** merges topics, alert rules and saved briefings.
- **Removed:** Today desk panels and Arrange panels, the Views dialog and Focus mode, duplicate theatre-level strips, the ticker, the top-level Ask AI chip (it becomes "Ask about this" on a story).
- Every old hash URL redirects to its new home.

## Story presentation

- **Row:** `time | THEATRE | headline | n src | severity`, one line plus muted meta, 44px.
- **Detail pane:**
  1. Headline and meta
  2. AI What happened / Why it matters / What to watch, cited
  3. Sources
  4. Context, collapsed
  5. Actions
- **Fallback chain for the summary:** AI story card → Situation assessment → publisher summary.

## Design system

- `tokens.css`: 4 font sizes (11/12/13/16), 3 weights, a 2/4/8/12/16 spacing scale and one palette.
- Colour use: severity colour only as a rule or number chip, accent only for actions.
- Mono only for numbers, times and dates.
- One panel-head pattern, one chip and two button variants.

## Pipeline

- Fix self-corroboration, extra-regional mis-tags and feed failures.
- Add ReliefWeb, Sudans Post, Rudaw, Middle East Monitor and official news-agency searches.
- Order Google News searches by priority.
- Use one shared theatre taxonomy for wire, signals and Situation.
- Bring UKMTO incidents into the wire.
- AI: write a desk note and per-story what/why/watch cards for the top multi-source stories.

## Later

- A single `data/events.json` event layer joining reports, signals, Situation, geo and market moves (needs a front-end migration).
- A GDELT gap filler for Libya, the Maghreb, the Horn and Sudan, once reachability from Actions is confirmed.
