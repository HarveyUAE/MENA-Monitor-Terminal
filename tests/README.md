# Browser smoke test

`map_smoke.mjs` drives the site with Playwright (chromium) at 1440x900 and 390x844 and checks the map and landing acceptance items: default view fit, wheel zoom, layer focus, popups and Escape, search, deep links, attribution and wire header layout. The exit code is the number of failed checks. The `browser-smokes` job in `.github/workflows/tests.yml` runs it with the other smokes (see below).

```
npm i --no-save playwright && npx playwright install chromium
python3 -m http.server 8765 &          # from the repo root
node tests/map_smoke.mjs http://localhost:8765/ /tmp/smoke-out
```

Screenshots are written to the output directory (default `tests/out/`). The script mirrors the worker's CORS header for localhost; behind a proxy it uses `HTTPS_PROXY` and bypasses localhost.

`snapshot_smoke.mjs` uses local fixtures to test switching scenario ledgers, opening the latest daily brief, and retaining and restoring map scores through a failed request. Run it against the same local server.

```
node tests/snapshot_smoke.mjs http://localhost:8765/
```

`news_reader_smoke.mjs` checks the headline reader and Full coverage at desktop and mobile widths with fixed feed fixtures. It covers typography, duplicate reporting, recap filtering, bookmarking and the return to News.

```
node tests/news_reader_smoke.mjs http://localhost:8765/
```

## Running without an http server (page routes)

Playwright is not a project dependency. Link it untracked, then serve the repo from disk through page routes at `http://localhost:8765/`:

```
ln -s /opt/node-tools/node_modules node_modules   # untracked, do not commit
ROOT=$PWD node tests/tv_smoke.mjs http://localhost:8765/ /tmp/o/tv
ROOT=$PWD node tests/events_smoke.mjs http://localhost:8765/ /tmp/o/ev
ROOT=$PWD node tests/exposure_smoke.mjs http://localhost:8765/ /tmp/o/ex
SERVE_ROOT=$PWD node tests/today_smoke.mjs http://localhost:8765/ /tmp/o/td
SERVE_ROOT=$PWD node tests/implications_smoke.mjs http://localhost:8765/ /tmp/o/im
SERVE_ROOT=$PWD AUDIT_STRICT=1 node tests/type_audit.mjs http://localhost:8765/ /tmp/o/ta
```

`ROOT` is read by `tv_smoke`, `events_smoke` and `exposure_smoke`; `SERVE_ROOT` by `today_smoke`, `implications_smoke` and `type_audit`. The other smokes take a base URL and need a local route-served page or a static server.

`tv_smoke.mjs` opens the collapsed "Desk panels" section (`#todayDesk`) before it uses the Live TV card, because the card lives inside it.

## News smokes and fixtures

The News smokes never read the day's data. `tests/lib/news_fixtures.mjs` (`routeNewsFixtures`) serves every data file the page asks for (`feed.json`, `news.json`, `summaries.json`, theatre levels, markets and others) from `tests/fixtures/news-layout/`, with the clock pinned to 2026-12-17T08:00:00Z. Files with no fixture fall through to the real path. To refresh the fixtures, copy a consistent set of `data/*.json` files from a current checkout into that directory, keep the `news.json` and `summaries.json` story ids in step (`summaries.json` is built from the events in `news.json`), then run the four smokes below and adjust only if the assertions describe real regressions.

- `news_layout_smoke.mjs`: first-screen cards at 1440, 390 and 320 px.
- `news_keyboard_smoke.mjs`: j/k, Enter, Esc, saved searches and the `m` shortcut.
- `wire_controls_smoke.mjs`: control budget (20 at 1440).
- `connectivity_smoke.mjs`: cross-tab links and the scenario set.
- `news_a11y_smoke.mjs`: axe-core (vendored under `vendor/axe-core/`, MPL-2.0, test use only) with 0 serious or critical issues on Stories, the overflow menu, the reader, Wire and Today, dark and light, at 1440, 390 and 320, plus keyboard and ARIA assertions.
- `wire_clusters.test.mjs`: unit tests for `wire-clusters.js`.

`explanations_smoke.mjs` checks at 1022 and 390 px that the section tabs line up, the risk scale sits above scores with 4.5:1 contrast, and each page explains its own numbers: probability and confidence, level and direction, exposure scope, price basis, comparison period and shipping evidence.

`saved_stories_smoke.mjs` saves a story, takes it off the fixture wire and checks the list, the reader, Undo, removal, an old entry with no copy, and a second tab.

Set `SMOKE_CPU_THROTTLE=4` to run any of these with the CPU throttled four times (`Emulation.setCPUThrottlingRate`), which exposes timing races. `robustness_smoke.mjs` also asserts the performance budget: repaint median under 35 ms for 20 or more cards, first story card within 4.5 s at 390 px with 4x throttle, and layout shift under 0.1 on Markets.

After editing any script or stylesheet, run `python3 scripts/bump_asset_versions.py` to refresh the `?v=` tags in `index.html` (`--check` lists stale ones; a pytest guards it).

`injection_smoke.mjs` puts markup and script links into every string of every data file, opens each view and fails if any of it becomes an element. Add new views to its `VIEWS` list.

## All smokes in one go (also run in CI)

`bash tests/run_smokes.sh [outDir]` starts a static server on port 8765, runs every `tests/*smoke*.mjs` headless with `ROOT` and `SERVE_ROOT` set, and lists the failures at the end. Playwright must be installed (`npm i --no-save playwright && npx playwright install chromium`).

The `browser-smokes` job in `.github/workflows/tests.yml` runs this script. A failure fails the run. The injection check has its own job. `type_audit.mjs` is not part of it: its desktop Today view fails at baseline (13 type combos against a maximum of 12) and it only reports INFO unless `AUDIT_STRICT=1`.

## Type audit and `AUDIT_STRICT`

`type_audit.mjs` checks typography, contrast and touch targets on every view, the event page and the Quick read drawer. It also opens every overlay (command bar, shortcuts, export dialog, country, theatre, chart and what's new drawers, provenance popover, toast, theatre map card and tooltip) and audits it like a view. The maplibre popup is not covered offline because its library comes from a CDN. By default the target checks are reported as `INFO (target, enforced with AUDIT_STRICT=1)` and do not change the exit code. With `AUDIT_STRICT=1` they fail, and the exit code is the number of failed checks. Other env vars: `SERVE_ROOT`, `AUDIT_ONLY=desktop|mobile`, `AUDIT_REPORT=1`.

Strict-only checks:

- Overlays: the same size, weight, combo, family and uppercase checks as views, zero inline `font` styles in each open dialog and in the brief (and an index.html source ratchet of 0), and every uppercase label at 11px, weight 600.
- Role parity: body text, `.bl`, and the citation marker (11px superscript, `.fn-link` source titles at 14px) render the same in the brief and in the country drawer; the toast has one style over a page or a dialog; the theatre map card and tooltip use the compact 12px/1.35 register with a 14px/650 title.
- Brief: one heading style, lists and paragraphs within 72ch, key judgments leaded like lists, the date is a `<time>`; in Terminal the date uses the data face and `.knum` labels stay sans.
- Export: while a chart is exported (real `data-png` button) the page keeps `html.term` and its type does not change.
- Shortcuts and command bar: group labels are 11px/600 uppercase, commands never wrap mid-word, and the command input is 16px on touch.

- Sizes in {11,12,14,16,20,26}, weights in {400,500,600,650}, and at most 12 size/line-height/weight combos per view.
- Rendered text contrast: for every visible text element on each view, the event page and the drawer (pressed states included), the text colour is blended over the nearest opaque ancestor background and must reach 4.5, or 3 for text of at least 24px or 18.66px at weight 600 or more. Run in Light, Dark and Terminal at desktop and in Light at mobile. SVG, canvas, the map, `[disabled]` and `[hidden]` are skipped, as is anything under a gradient or image background. Offenders are listed by selector with their ratio.
- `.prov` hit area (mobile, overview, scenarios, markets): `elementFromPoint` 11px above and below the chip centre must return the chip (24px target), and 1px outside its left and right edges must not.
- Today lead headline (`.today-story-lead h3`): computed font size at least 26px on desktop and 20px on mobile.
- Mobile touch targets of at least 44px for buttons, `a.btn`, summary and tabs.

Once the type, colour and layout work lands, the contrast, `.prov` and lead-size checks are meant to become always-on.

`landing_visuals_smoke.mjs` checks the Today status strip (published levels only, number and word on every light, one Brent figure with source and date, last material change), market tiles and their source labels, scenarios led by the ICD 203 word with the number second and band-move highlighting, the Gulf map frame and legend, and the absence of console errors, at desktop and mobile widths.

```
SERVE_ROOT=$PWD node tests/landing_visuals_smoke.mjs http://localhost:8765/ /tmp/o/lv
```

`status_smoke.mjs` checks the stale state on the status strip, the Today scenario card and the Scenarios view (clock set five days past the data), the "Automated assessment" label on Where views differ, and that Priority keeps a slot for each lane.

```
SERVE_ROOT=$PWD node tests/status_smoke.mjs http://localhost:8765/
```

`single_download_smoke.mjs` opens the site at its public address with every file served from the repository. It fails if opening the page sends a data file twice, or if an out-of-date published wire is not replaced by the newer one on `main`.
- `first_headlines_smoke.mjs`: the first headlines come from `data/top.json` (written by `scripts/top_stories.mjs`) while the full wire downloads, and the wire replaces them with the same stories.
- `travel_advice_smoke.mjs`: US and UK travel advice on the country card and in the full profile.
- `opening_budget_smoke.mjs`: limits on what a phone downloads and builds to open Today.
- `failed_data_smoke.mjs`: a file that fails to load is not reported as "nothing".
- `phone_map_smoke.mjs`: a phone gets the drawn map first and the interactive one on request.
- `lazy_views_smoke.mjs`: a page is drawn when it opens, not when Today loads.

`opening_time_smoke.mjs` measures how long Today takes to open on a computer and on a slowed phone and fails past the limits at its top. Without an https address it serves this repository itself, compressed as on GitHub Pages. `.github/workflows/speed.yml` runs it on the live site twice a day.
