#!/usr/bin/env bash
# Install Playwright, Chromium and the fonts it needs on a CI runner. Usage: bash tests/install_browser.sh <playwright version>
# The runner already has Chromium's libraries, so the system packages are 22 MB of fonts. Ubuntu's mirror sometimes serves
# them at 27 kB/s, and on 30 December 2026 that alone used up the time limit of two test jobs. The packages are kept in
# /var/tmp/apt-archives (a folder that apt's own user can write to), which the workflow caches, so apt downloads only what is missing or has a newer version.
set -euo pipefail
archives=/var/tmp/apt-archives
mkdir -p "$archives/partial"
echo "Dir::Cache::Archives \"$archives\";" | sudo tee /etc/apt/apt.conf.d/99playwright-archives >/dev/null
npm install --no-save --no-package-lock "playwright@$1"
npx playwright install --with-deps chromium
# apt writes as root and keeps a lock file and a partial folder that the cache step could not read.
sudo rm -rf "$archives/partial" "$archives/lock"
sudo chown -R "$(id -u):$(id -g)" "$archives"
