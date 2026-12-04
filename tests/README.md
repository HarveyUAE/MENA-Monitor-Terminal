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
