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
| Focus mode | Removed: Today itself now opens on one lead and one large map | Not needed |
| Rearrangeable panels | **Arrange panels**, at the foot of Today and in **Views**: one list that orders and hides the panels under the first screen (stored in the browser). No free dragging or resizing: it let a reader break the page and helped nobody find an answer | Different, on purpose |
| Shareable URL state | Map view, window and preset are in the URL hash | Already had |
| AI world brief with citations | "The Gulf in 60 seconds" and the daily brief, with sources | Already had |
| Country instability index, and a five-factor country scorecard | Six-dimension scorecards for 20 economies: heatmap, radar, comparison, rationale and source per score, history | Different: theirs covers far more countries |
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

## How the two are built (read from its public code, 24 December 2026)

World Monitor's code is AGPL-3.0. Since 25 December 2026 this project uses some of it, unchanged or as noted, to read the OFAC,
UK and UN sanctions lists, EU sanctions laws, US navigation warnings and internet connectivity: see [third_party/worldmonitor](../third_party/worldmonitor/README.md). The
Trust page uses its published credibility formula and part of its public publisher tables, and says so. A separate comparison
job runs its public code only to measure news coverage.

| Part | worldmonitor.app | MENA Monitor | Verdict |
|---|---|---|---|
| Serving data | Vercel edge functions over Redis, about 280 collector scripts on Railway, cache tiers from 1 minute to 1 day | Static files on GitHub Pages, written by GitHub Actions (headlines every 15 minutes, other data less often); one Cloudflare Worker reads 39 news feeds every 3 minutes and rests those that fail | Theirs scales further. Ours has far fewer parts to run |
| First screen | A shell that already contains the current World Brief, then two groups of cached data | One style file and one small data file with the first headlines, today's briefing title and the lines on the featured theatres, before the full wire | Theirs paints first by 0.2 to 0.4 s. On a phone its first large text was a placeholder in our visits, ours a headline |
| Drawing | Panels load when needed | A page is drawn when it is opened; a phone gets a drawn map first and loads the interactive one on a tap | About level on a computer; theirs builds fewer elements on a phone |
| Size and speed limits | Code size, startup requests and API response time are checked on code changes, and layout time twice a day on the live site | On every pull request: page code, map library, data, page elements, and the time to the first and largest item, time blocked, movement and files that hold back the first paint, on a computer and a slowed phone; the times again twice a day on the live site | Level for what each site has: ours has no API times to limit beyond the Worker, which is not timed |
| A source that answers but has gone silent | A content-age limit for many sources, with a warning at 80% of it | For ship traffic and commodity prices, a limit on the age of the newest reading as well as on our last check, with a warning at 80% of the limit; a notice for think tanks that are silent for 45 days, and news feeds silent for 30 | Level in kind; theirs covers more sources |
| AI text | In its main and country briefs, a sentence is dropped if its figures or names are not in what it cites; its chat adds a warning to unsupported prices, scores and probabilities | Figures are checked against the reports behind the text, and a line that fails is not published, with some gaps for numbers written as words; the brief is also checked for names, blame and claims; Ask leaves out lines whose figures are not in the cited records | Level: the same kind of check, not a comparison of accuracy |
| Ship traffic | PortWatch against a year earlier, its own ship tracking, and the same second Hormuz count as ours, every 30 minutes, with cargo, transfers and sanctions checks | PortWatch against a normal year for three straits; from the second source, hourly: crossings of Hormuz and Bab el-Mandeb that include ships whose signal disappeared, low estimates of the oil and gas leaving through Hormuz, dry cargo, crude loaded at Fujairah with its tankers, and oil moved between ships in the Gulf of Oman. These feed the theatre levels, chokepoints and projections | Level on what is counted. Ours also checks ships near Hormuz against the US and UK lists by number. Theirs follows ships itself and is renewed twice as often |
| Travel advice | US, UK and Australian advice worldwide, US embassy alerts and health notices, hourly; in a panel, and it raises the country index | US, UK, Canadian and German advice for 20 countries and US health notices, checked hourly (Canada renews its file only every week or two), and US embassy alerts a few embassies an hour, with date and link; on each country and side by side in one table, kept out of the score | Level for our region: four governments against three. Theirs covers the world and has Australia, whose site did not answer us |
| When data fails to load | We did not test theirs; it has browser tests for its country brief | Each main data file was failed once by hand on a computer-size screen, and the false "nothing happened" messages found were fixed; tests repeat this for the desk file and the wire | Not compared |
| Accounts, alerts by email, an API and an MCP server | Yes, partly paid | No | Theirs. Left out by choice, see below |

### Opening the page, measured the same way

Chromium in one data centre, new visit each time, 25 December 2026, 06:02 to 06:05 UTC, the middle of three runs. The phone is
Chromium with an iPhone 13 screen, not Safari, with the processor slowed four times. "Blocked" is the time the page could not
react to a touch in the first 15 seconds, counted in stretches over 50 ms. World Monitor was measured at `/dashboard`.

| | Computer: World Monitor | Computer: ours | Phone: World Monitor | Phone: ours |
|---|---|---|---|---|
| First thing drawn | **0.2 s** | 0.5 s | **0.2 s** | 0.4 s |
| Largest item drawn | **0.2 s** | 0.5 s | **0.2 s**, a placeholder text | 0.6 s, a headline |
| Blocked | **0.03 s** | 0.5 s | 1.7 s | 1.5 s, about the same |
| Elements | **4,140** | 4,619 | **2,496** | 4,483 |
| Downloaded | 3.1 MB | **2.3 MB** | 2.9 MB | **1.9 MB** |
| Requests | 341 | **91** | 341 | **84** |

Seven hours earlier, measured the same way, ours drew its largest item after 1.9 s on a computer and 3.8 s on a phone, and
built 7,672 and 6,886 elements. World Monitor still paints first, and on a computer it is blocked for far less time. The network
was not slowed, and content inside embedded frames from other sites may not be counted. Three runs from one place show the size
of a difference, not its exact value.

## Where World Monitor is still ahead

Read from its code; these features were not tried on its live site.

- **Language:** its interface is available in Arabic, Persian, Turkish and more than 20 other languages, with a right-to-left layout.
  Ours is in English only. For readers in this region this is probably its clearest lead.
- **Local signals:** sirens in Israel, Telegram channels, grocery prices in
  the UAE and Saudi Arabia, and series on displacement, reservoirs and fuel shortages. We have none of these.
- **Reach:** the whole world, against 20 countries here.
- **Scale:** its servers and collectors carry far more sources, and renew ship data every 30 minutes against hourly here.
- **Ships:** its own tracking.
- **First paint:** by 0.2 to 0.4 s, with less work for the browser on a computer and fewer elements on a phone.
- **Apps and accounts:** it can be installed as an app, and offers sign-in, alerts by email, Slack, Discord, Telegram and the browser,
  an API and an MCP server. Accounts are left out here by choice.

## What was taken from its code (closed 25 December 2026)

Every collector in its repository was gone through once, for what helps a reader in this region. This is the full result.

| Taken | How |
|---|---|
| Sanctions changes (US, UK, UN) and US navigation warnings | Its readers, with our regional filter |
| EU sanctions listings | Its reader of the Official Journal. The EU's own file has not been updated without a login since 16 December 2026. Names added only, no removals |
| Listed ships near Hormuz | Its idea, our code: by IMO or radio number, never by name |
| Internet connectivity | Its IODA reader. Its first warning is at a 5% drop; ours needs half for three hours. Replayed over May 2025 to December 2026 that gave Iran's three long shutdowns and nothing else |
| Calls at 11 ports, against 2025 | The same IMF source, our code |
| Ways around the straits | Its idea. Its list was checked and rewritten: it sends Gulf cargo round the Cape, which a ship inside the Gulf cannot reach, and leaves out Iraq's line to Türkiye |
| FATF lists | Not its reader, which FATF's site refuses. Entered by hand three times a year |
| The way it uses AI: no text without a source, cheap models for routine work, a spending limit | Our code, see `scripts/ai_drafts.py` |

| Looked at and left out | Why |
|---|---|
| Oil production (JODI) | Most Gulf figures are blank in the months that matter |
| Conflict events (ACLED, UCDP) | Need an account, with limits on publishing the data |
| Flight notices, military flights, Cloudflare outages | Need paid or private keys. Flights already come from adsb.lol; the outage layer uses Cloudflare Radar too if a key is added |
| Sirens in Israel, Telegram channels | Need an Israeli proxy, or a session that never sleeps. Worth another look if the site gets a server |
| US Entity List and other trade lists | One file of 113 MB for a few regional names. The sanctions lists come first |
| Prediction markets, radiation, cyclones, displacement, food prices, tenders, sovereign funds | Not here. Few readers of this site would act on them |
| Lists kept by hand in its code (bases, pipelines, cables) | Already here, with sources |

Nothing else is planned. A new feature there is worth a look only if it answers a question this site cannot.

Taken from its page on 25 December and changed:

- **Country timeline.** Theirs draws the events now in memory. Ours is built from the seven-day headline archive, because the live wire
  holds little more than today and made a busy week look quiet. It shows headlines, not dots, and only stories that two outlets carried, and worded by one that is neither state nor partisan.
- **City cameras.** Theirs lists fixed videos; those for Mecca and Medina had ended. Ours reads the operator's channel every three hours and
  hides a camera that is not live. Beirut and Tel Aviv have no stream whose operator can be named, so they are left out.

## Not adopted, by design

- **Worldwide scope:** 63 layer types, about 1,000 feeds, 190-country deep dives. This site is regional; adding
  global layers would dilute it and the sources are not reviewed here.
- **Sibling monitors** (tech, finance, commodity, energy, good news).
- **Pro tier, sign-in, saved cloud layouts, email and Slack briefs, MCP/REST API.**
- **Mission and the Analyst:** not built. They depend on accounts or paid models. Saved views stand in for workspace tabs and live only in the browser.

## Where this site goes further

- Every score and level carries its rationale and source; scenarios use ICD 203 likelihood language.
- Methodology, data-freshness and "where views differ" are first-class views.
- The page's own code and the map library are served from the site itself, as static files. The map's background comes from CARTO.
