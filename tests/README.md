# Browser smoke test

`map_smoke.mjs` drives the site with Playwright (chromium) at 1440x900 and 390x844 and checks the map and landing acceptance items: default view fit, wheel zoom, layer focus, popups and Escape, search, deep links, attribution and wire header layout. The exit code is the number of failed checks. It is not part of CI because Playwright is not a project dependency and needs network access.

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

## Type audit and `AUDIT_STRICT`

`type_audit.mjs` checks typography, contrast and touch targets on every view, the event page and the Quick read drawer. By default the target checks are reported as `INFO (target, enforced with AUDIT_STRICT=1)` and do not change the exit code. With `AUDIT_STRICT=1` they fail, and the exit code is the number of failed checks. Other env vars: `SERVE_ROOT`, `AUDIT_ONLY=desktop|mobile`, `AUDIT_REPORT=1`.

Strict-only checks:

- Sizes in {11,12,14,16,20,26}, weights in {400,500,600,650}, and at most 12 size/line-height/weight combos per view.
- Rendered text contrast: for every visible text element on each view, the event page and the drawer (pressed states included), the text colour is blended over the nearest opaque ancestor background and must reach 4.5, or 3 for text of at least 24px or 18.66px at weight 600 or more. Run in Light, Dark and Terminal at desktop and in Light at mobile. SVG, canvas, the map, `[disabled]` and `[hidden]` are skipped, as is anything under a gradient or image background. Offenders are listed by selector with their ratio.
- `.prov` hit area (mobile, overview, scenarios, markets): `elementFromPoint` 11px above and below the chip centre must return the chip (24px target), and 1px outside its left and right edges must not.
- Today lead headline (`.today-story-lead h3`): computed font size at least 26px on desktop and 20px on mobile.
- Mobile touch targets of at least 44px for buttons, `a.btn`, summary and tabs.

Once the type, colour and layout work lands, the contrast, `.prov` and lead-size checks are meant to become always-on.
