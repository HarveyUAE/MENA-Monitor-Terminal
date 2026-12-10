#!/usr/bin/env python3
"""Serve the MENA situation snapshot and refresh it independently of web traffic."""
import json
import os
import shutil
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from event_monitor import ROOT, collect_snapshot, fetch

STATE = Path(os.environ.get("MENA_SITUATION_STATE", "/data"))
SNAPSHOT = STATE / "situation.json"
BROAD = "https://raw.githubusercontent.com/HarveyUAE/MENA-Monitor-Terminal/main/data/feed.json"
ALLOWED_ORIGIN = "https://harveyuae.github.io"
INTERVAL = 300


def update_forever():
    while True:
        started = time.monotonic()
        try:
            try:
                broad = json.loads(fetch(BROAD, timeout=9))
            except (OSError, ValueError):
                broad = {}
            collect_snapshot(SNAPSHOT, broad=broad)
        except Exception as error:
            # The last successful snapshot is atomically retained across a failed cycle.
            print(f"Situation update failed: {type(error).__name__}: {error}", flush=True)
        time.sleep(max(0, INTERVAL - (time.monotonic() - started)))


class Handler(BaseHTTPRequestHandler):
    timeout = 10  # drop idle/slow connections (Slowloris)

    def do_GET(self):
        if self.path == "/health":
            try:
                age = time.time() - SNAPSHOT.stat().st_mtime
                ok = age < INTERVAL * 6 + 600
            except OSError:
                ok = True  # still awaiting first snapshot; the seed copy covers this
            payload = b'{"status":"ok"}\n' if ok else b'{"status":"stale"}\n'
            status = 200 if ok else 503
        elif self.path.split("?", 1)[0] == "/situation.json":
            try:
                payload = SNAPSHOT.read_bytes()
                status = 200
            except OSError:
                payload = b'{"error":"awaiting first source check"}\n'
                status = 503
        else:
            payload = b'{"error":"not found"}\n'
            status = 404
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "public, max-age=30" if status == 200 and self.path != "/health" else "no-store")
        self.send_header("Access-Control-Allow-Origin", ALLOWED_ORIGIN)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):
        if self.path not in {"/health", "/situation.json"}:
            super().log_message(format, *args)


def main():
    os.umask(0o022)
    STATE.mkdir(parents=True, exist_ok=True)
    if os.getuid() == 0:
        os.chown(STATE, 65532, 65532)
        if SNAPSHOT.exists():
            os.chown(SNAPSHOT, 65532, 65532)
        os.setgroups([])
        os.setgid(65532)
        os.setuid(65532)
    seed = ROOT / "data" / "situation.json"
    if not SNAPSHOT.exists() and seed.exists():
        shutil.copyfile(seed, SNAPSHOT)
    threading.Thread(target=update_forever, daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
