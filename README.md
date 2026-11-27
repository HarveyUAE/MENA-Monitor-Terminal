# MENA Risk Terminal

Geopolitical and market risk from the Gulf to the Maghreb: live headlines, chokepoints, scenarios, country risk profiles, analyst disagreements, Gulf markets and live TV, in one page.

## How it stays fresh

| Layer | What | How often | How |
|---|---|---|---|
| Headlines | ~40 public news feeds (Bloomberg, BBC, FT, Al Jazeera, The National, Gulf News, Al-Monitor, Reuters and AP via Google News, and more), filtered to the region, de-duplicated and graded | Every 15 minutes | GitHub Actions runs `scripts/fetch_feeds.py` and commits `data/feed.json` |
| Analysis | Daily brief, scenarios and probabilities, country scores and profiles, chokepoint status, market data | Every 2 hours in Gulf business hours, every 6 hours overnight | Claude research runs push `data/desk.json` to the `claude/desk-data` branch; the 15-minute workflow copies it into `main` |
| Live TV | Official YouTube live channels | Live | Embedded YouTube players; channel ids in `data/tv.json` |

The page itself is static (`index.html`) and re-reads the data files every 5 minutes, so it updates while open.

## Files

- `index.html` - the dashboard
- `data/feed.json` - automated headlines (last 72 hours)
- `data/desk.json` - analysis written by the desk
- `data/tv.json` - YouTube channel ids for the live TV wall
- `mena-geo.json` - map outlines
- `scripts/fetch_feeds.py` - the headline collector (Python standard library only)

Analysis from public sources; not investment advice. Automated headlines are labelled with their source and an Admiralty-style reliability grade; items via Google News are capped at C3 unless the publisher is a recognised wire.
