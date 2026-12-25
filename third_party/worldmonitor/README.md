# Code from World Monitor

These files come from [World Monitor](https://github.com/koala73/worldmonitor), commit `b473c1aa5ecf196251d5b4bdd90e2ad8a0fecec8`
(25 December 2026). Copyright (C) 2024-2026 Elie Habib. They are licensed under **AGPL-3.0-only**: see [LICENSE](LICENSE).
MENA Monitor is not affiliated with or endorsed by World Monitor.

| File | Changed here? |
| --- | --- |
| `scripts/_uk-sanctions.mjs`, `_un-sanctions.mjs` | Yes, 25 December 2026: each record also carries the day it was listed (`listedAt`) |
| `scripts/_sanctions-changes.mjs`, `_sema-sanctions.mjs`, `_html-entities.mjs`, `_content-age-helpers.mjs` | No |
| `scripts/_eu-official-journal.mjs` | Yes, 25 December 2026: looks back 60 days instead of 180, names the laws it could not read, keeps 1,500 characters of the reasons instead of 240, and carries the one constant it took from `_eu-sanctions.mjs` |
| `scripts/lib/ioda-connectivity.mjs` | No |
| `scripts/shared/*`, `server/_shared/nga-broadcast-warnings.ts`, `api/_abort-signal.js` | No |
| `scripts/_ofac-parse.mjs` | Yes, 25 December 2026: the OFAC parser and its helpers, taken out of `scripts/seed-sanctions-pressure.mjs`; programme codes with spaces are accepted, and ships' radio numbers (MMSI) are kept |
| `scripts/_seed-utils.mjs`, `package.json` | Written for MENA Monitor |

`_sema-sanctions.mjs` is here for its name helpers. Canada's list is not read. `node_modules/sax` is
[sax](https://github.com/isaacs/sax-js) 1.8.1, under its own licence.

`scripts/listed_ships.py` in the main project follows the idea of `scripts/seed-hormuz-monitor.mjs`, which is not copied.

`scripts/official_records.mjs` in the main project uses these files. To update them, copy the newer versions over, change the
commit above and run `node --test tests/official_records.test.mjs tests/connectivity.test.mjs`. `scripts/connectivity.mjs` uses the IODA one.
