# Testing MENA Monitor

MENA Monitor is in **beta**. Open the [live site](https://harveyuae.github.io/MENA-Monitor-Terminal/), use it as you normally would, and tell us what is wrong. There is nothing to install and no account on the site. You need a GitHub account to report.

## What to test

About 20 minutes is enough. Start with the first two if you follow the region.

1. **Can you tell what is happening?** Open Today. After one minute, can you say how things stand in the Gulf and at Hormuz, Bab el-Mandeb and Suez?
2. **Do you believe it?** Open three stories you know something about. Is the severity right? Does the source label match the reports? Do the grouped reports describe the same event?
3. **Risk levels and scenarios.** Pick one country and one scenario. Would you defend that level or probability? If not, which fact is missing or misread?
4. **Finding things.** Find a story from yesterday, one country's profile and today's Brent price. Where did you get stuck?
5. **Your phone.** Repeat step 1 on it.
6. **Ask AI.** Ask one question you know the answer to and check its sources. Each visitor has 20 questions a day.

## How to report

[Choose a form](https://github.com/HarveyUAE/MENA-Monitor-Terminal/issues/new/choose):

- **Wrong information**: a severity, label, risk level, figure or date that is not right. These help most. A link to a source settles it fastest.
- **Something is broken**: a page, button or layout that does not work.

Reports are public. Leave out personal and confidential information. For a security problem, follow [SECURITY.md](SECURITY.md) instead.

## What we already know

- Levels, scores, scenarios and briefs are written automatically and nobody reviews them before they are published.
- English only.
- A country can have no risk level when the latest review could not support one.

## Changing the code

Open an issue first, so that nobody builds something that will not be merged. Then:

1. Branch from `main` and keep to one subject per pull request.
2. Edit the separate CSS files, never `site.css`. After any JS or CSS change run `python3 scripts/bump_asset_versions.py`.
3. Do not edit generated files in `data/`. The scheduled jobs overwrite them.
4. Run the checks:

   ```
   python3 -m pytest -q scripts
   node --test worker/test.mjs storylines.test.mjs tests/*.test.mjs
   ```

   Browser checks are described in [tests/README.md](tests/README.md). Pages follow [docs/DESIGN-SPEC.md](docs/DESIGN-SPEC.md).

By contributing you agree that your code is licensed under [AGPL-3.0-only](LICENSE).
