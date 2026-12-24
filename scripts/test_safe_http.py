"""Bounded decompression and SSRF-safe fetching shared by the collectors."""
import gzip
import http.server
import io
import os
import socket
import sys
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
import zlib
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
import fetch_feeds  # noqa: E402
import pink_sheet  # noqa: E402
import refresh_calendar  # noqa: E402
import refresh_research  # noqa: E402
import refresh_tv  # noqa: E402
import safe_http  # noqa: E402

PUBLIC = "93.184.216.34"


class Response(io.BytesIO):
    def __init__(self, body, encoding=""):
        super().__init__(body)
        self.headers = {"Content-Encoding": encoding}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class UrlChecks(unittest.TestCase):
    def test_non_http_schemes_are_refused(self):
        for url in ("file:///etc/passwd", "ftp://example.com/x", "data:text/plain,hi", "gopher://example.com/", "javascript:1", "//example.com/x", ""):
            with self.assertRaises(safe_http.UnsafeURL, msg=url):
                safe_http.check_url(url)

    def test_private_loopback_and_link_local_hosts_are_refused(self):
        for host in ("127.0.0.1", "127.1.2.3", "10.0.0.5", "172.16.0.1", "192.168.1.1", "169.254.169.254", "0.0.0.0",
                     "[::1]", "[fe80::1]", "[fc00::1]", "[::ffff:127.0.0.1]", "[::ffff:169.254.169.254]", "100.64.0.1", "224.0.0.1"):
            with self.assertRaises(safe_http.UnsafeURL, msg=host):
                safe_http.check_url(f"http://{host}/x")

    def test_credentials_in_the_url_are_refused(self):
        with self.assertRaises(safe_http.UnsafeURL):
            safe_http.check_url(f"https://user:pw@{PUBLIC}/x")

    def test_public_addresses_pass(self):
        self.assertEqual(safe_http.check_url(f"https://{PUBLIC}/feed").hostname, PUBLIC)

    def test_a_name_with_any_private_answer_is_refused(self):
        def answers(host, port, **_):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC, 80)), (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.9", 80))]
        with mock.patch("socket.getaddrinfo", answers):
            with self.assertRaises(safe_http.UnsafeURL):
                safe_http.check_url("http://mixed.example/x")

    def test_unresolvable_names_are_refused(self):
        with mock.patch("socket.getaddrinfo", side_effect=socket.gaierror("no such host")):
            with self.assertRaises(safe_http.UnsafeURL):
                safe_http.check_url("http://nowhere.example/x")

    def test_a_name_that_changes_its_answer_cannot_reach_an_internal_host_at_connect_time(self):
        answers = iter([[(socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC, 80))],
                        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))]])
        with mock.patch("socket.getaddrinfo", lambda *a, **k: next(answers)), mock.patch("socket.socket") as sock:
            safe_http.check_url("http://rebind.example/x")  # first lookup: public
            with self.assertRaises(safe_http.UnsafeURL):
                safe_http._connect_public(("rebind.example", 80), 5)  # second lookup: loopback
            sock.assert_not_called()


class Handler(http.server.BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        Handler.seen.append(self.path)
        if self.path == "/redirect-internal":
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/secret")
        elif self.path == "/redirect-file":
            self.send_response(302)
            self.send_header("Location", "file:///etc/passwd")
        else:
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")
            return
        self.end_headers()

    def log_message(self, *args):
        pass


class Servers(unittest.TestCase):
    def setUp(self):
        Handler.seen = []
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_an_internal_target_is_never_contacted(self):
        with self.assertRaises(OSError):
            safe_http.fetch_bytes(f"http://127.0.0.1:{self.port}/x")
        self.assertEqual(Handler.seen, [])

    def pretend_start_is_public(self):
        real = safe_http.public_addresses

        def fake(host, port=None):
            if host == "start.test":
                return [(socket.AF_INET, ("127.0.0.1", port))]
            return real(host, port)
        return mock.patch.object(safe_http, "public_addresses", fake)

    def test_a_redirect_to_an_internal_host_is_blocked_after_the_first_hop(self):
        with self.pretend_start_is_public():
            self.assertEqual(safe_http.fetch_bytes(f"http://start.test:{self.port}/fine"), b"ok")
            with self.assertRaises(urllib.error.URLError):
                safe_http.fetch_bytes(f"http://start.test:{self.port}/redirect-internal")
        self.assertNotIn("/secret", Handler.seen)

    def test_a_redirect_to_a_file_url_is_blocked(self):
        with self.pretend_start_is_public():
            with self.assertRaises(urllib.error.URLError):
                safe_http.fetch_bytes(f"http://start.test:{self.port}/redirect-file")

    def test_every_collector_refuses_an_internal_url(self):
        url = f"http://127.0.0.1:{self.port}/x"
        with self.assertRaises(OSError):
            fetch_feeds.fetch(url)
        with self.assertRaises(OSError):
            refresh_research.fetch(url)
        with self.assertRaises(OSError):
            refresh_calendar.fetch(url)
        with self.assertRaises(OSError):
            refresh_tv.http(url)
        self.assertEqual(Handler.seen, [])


class Limits(unittest.TestCase):
    def test_decompression_bomb_is_rejected_but_normal_bodies_pass(self):
        bomb = gzip.compress(b"0" * 5_000_000)
        with self.assertRaises(safe_http.FetchError):
            safe_http.bounded_decompress(bomb, "gzip", limit=1_000_000)
        with self.assertRaises(safe_http.FetchError):
            safe_http.bounded_decompress(zlib.compress(b"0" * 5_000_000), "deflate", limit=1_000_000)
        self.assertEqual(safe_http.bounded_decompress(gzip.compress(b"ok"), "gzip"), b"ok")
        self.assertEqual(safe_http.bounded_decompress(zlib.compress(b"ok"), "deflate"), b"ok")
        with self.assertRaises(safe_http.FetchError):
            safe_http.bounded_decompress(b"not gzip", "gzip")

    def test_an_oversized_identity_body_is_rejected(self):
        with self.assertRaises(safe_http.FetchError):
            safe_http.bounded_decompress(b"x" * 11, "", limit=10)

    def test_raw_body_cap_raises_instead_of_truncating(self):
        self.assertEqual(safe_http.read_capped(io.BytesIO(b"abc"), 3), b"abc")
        with self.assertRaises(safe_http.FetchError):
            safe_http.read_capped(io.BytesIO(b"abcd"), 3)

    def test_a_server_that_drips_bytes_cannot_hold_a_job(self):
        clock = iter(range(0, 1000, 10))
        endless = mock.Mock(read1=lambda size: b"x")
        with mock.patch.object(safe_http.time, "monotonic", lambda: next(clock)):
            with self.assertRaisesRegex(safe_http.FetchError, "60 seconds"):
                safe_http.read_capped(endless, 1_000_000)

    def test_a_body_arriving_in_parts_is_read_whole(self):
        parts = iter([b"ab", b"c", b""])
        self.assertEqual(safe_http.read_capped(mock.Mock(read1=lambda size: next(parts)), 10), b"abc")

    def test_fetch_bytes_caps_both_the_wire_and_the_decoded_size(self):
        bomb = gzip.compress(b"0" * 5_000_000)
        with mock.patch.object(safe_http, "open_url", lambda *a, **k: Response(bomb, "gzip")):
            with self.assertRaises(safe_http.FetchError):
                safe_http.fetch_bytes("https://example.com/f", max_decoded=1_000_000)
            with self.assertRaises(safe_http.FetchError):
                safe_http.fetch_bytes("https://example.com/f", max_bytes=100)
            self.assertEqual(len(safe_http.fetch_bytes("https://example.com/f")), 5_000_000)

    def test_a_spreadsheet_part_that_unzips_too_large_is_refused(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("xl/workbook.xml", b"0" * 100_000)
        with zipfile.ZipFile(io.BytesIO(buffer.getvalue())) as workbook:
            with mock.patch.object(pink_sheet, "MAX_MEMBER_BYTES", 1000):
                with self.assertRaises(ValueError):
                    pink_sheet.read_member(workbook, "xl/workbook.xml")
            self.assertEqual(len(pink_sheet.read_member(workbook, "xl/workbook.xml")), 100_000)


class OpenerShape(unittest.TestCase):
    def test_the_opener_speaks_only_http_and_https_and_ignores_proxies(self):
        names = {type(handler).__name__ for handler in safe_http.OPENER.handlers}
        self.assertTrue({"_HttpHandler", "_HttpsHandler", "SafeRedirect"} <= names)
        self.assertFalse({"ProxyHandler", "FileHandler", "FTPHandler", "DataHandler"} & names)
        with self.assertRaises(urllib.error.URLError):
            safe_http.OPENER.open(urllib.request.Request("file:///etc/passwd"))


if __name__ == "__main__":
    unittest.main()
