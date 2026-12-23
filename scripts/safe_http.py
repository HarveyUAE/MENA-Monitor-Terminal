"""Bounded, SSRF-safe HTTP for the collectors.

Every connection, including each redirect hop, goes only to http(s) hosts whose resolved addresses are all
public (no private, loopback, link-local, multicast or reserved ranges). The check runs when the socket is
opened and the validated address is the one connected to, so a name that changes its answer between a check and
the connection cannot reach an internal host. Response bodies are capped, and compressed bodies are capped
after decompression. Environment proxies are deliberately not used.
"""
import functools
import http.client
import ipaddress
import socket
import time
import urllib.error
import urllib.request
import zlib
from urllib.parse import urlsplit

MAX_BODY_BYTES = 8_000_000
MAX_DECOMPRESSED_BYTES = 32_000_000
MAX_BODY_SECONDS = 60


class FetchError(OSError):
    """Any failure to download or decode a source, so callers need catch only OSError."""


class UnsafeURL(FetchError):
    """The URL, or a redirect target, is not a public http(s) address."""


def _is_public(address):
    """Globally routable and not multicast (is_global alone still admits multicast ranges)."""
    return address.is_global and not (address.is_multicast or address.is_loopback or address.is_link_local
                                      or address.is_private or address.is_reserved or address.is_unspecified)


def public_addresses(host, port=None):
    """Resolve ``host`` and return its addresses, raising UnsafeURL unless every one is globally routable."""
    if not host:
        raise UnsafeURL("URL has no host")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as error:
        raise UnsafeURL(f"cannot resolve {host}: {error}") from error
    addresses = []
    for family, _type, _proto, _name, sockaddr in infos:
        address = ipaddress.ip_address(sockaddr[0].split("%", 1)[0])
        if getattr(address, "ipv4_mapped", None):
            address = address.ipv4_mapped
        if not _is_public(address):
            raise UnsafeURL(f"{host} resolves to a non-public address")
        addresses.append((family, sockaddr))
    if not addresses:
        raise UnsafeURL(f"{host} has no address")
    return addresses


def _public_host(host):
    try:
        public_addresses(host)
        return True
    except UnsafeURL:
        return False


def _connect_public(address, timeout=socket.getdefaulttimeout(), source_address=None):
    host, port = address
    last = None
    for family, sockaddr in public_addresses(host, port):
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            return sock
        except OSError as error:
            sock.close()
            last = error
    raise last or UnsafeURL(f"cannot connect to {host}")


class _Http(http.client.HTTPConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _connect_public


class _Https(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _connect_public


class _HttpHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_Http, req)


class _HttpsHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_Https, req, context=self._context)


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects only to http(s) public hosts and never downgrade https to http."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urlsplit(req.full_url), urlsplit(newurl)
        if new.scheme not in ("http", "https") or (old.scheme == "https" and new.scheme != "https"):
            raise urllib.error.URLError(f"blocked redirect to {new.scheme or 'unknown'} URL")
        if not new.hostname or not _public_host(new.hostname):
            raise urllib.error.URLError("blocked redirect to a non-public host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def build_opener():
    """An opener that speaks only http and https, with no proxy, file, ftp or data handlers."""
    opener = urllib.request.OpenerDirector()
    for handler in (urllib.request.HTTPDefaultErrorHandler(), SafeRedirect(), _HttpHandler(), _HttpsHandler(),
                    urllib.request.HTTPErrorProcessor(), urllib.request.UnknownHandler()):
        opener.add_handler(handler)
    return opener


OPENER = build_opener()


def check_url(url):
    """Refuse anything but a public http(s) URL before any request is made."""
    parts = urlsplit(url if isinstance(url, str) else getattr(url, "full_url", ""))
    if parts.scheme not in ("http", "https"):
        raise UnsafeURL(f"blocked {parts.scheme or 'missing'} URL scheme")
    if parts.username or parts.password:
        raise UnsafeURL("URL carries credentials")
    public_addresses(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
    return parts


def bounded_decompress(data, encoding, limit=MAX_DECOMPRESSED_BYTES):
    """Decompress gzip/deflate without letting a small body expand past ``limit`` bytes."""
    if encoding not in ("gzip", "deflate"):
        if len(data) > limit:
            raise FetchError("body too large")
        return data
    wbits = 31 if encoding == "gzip" else zlib.MAX_WBITS
    try:
        try:
            inflater = zlib.decompressobj(wbits)
            out = inflater.decompress(data, limit + 1)
        except zlib.error:
            if encoding != "deflate":
                raise
            inflater = zlib.decompressobj(-zlib.MAX_WBITS)  # raw deflate streams
            out = inflater.decompress(data, limit + 1)
    except (zlib.error, EOFError) as error:
        raise FetchError(f"bad {encoding} body: {error}") from error
    if len(out) > limit:
        raise FetchError("decompressed body too large")
    return out


def read_capped(response, limit, seconds=MAX_BODY_SECONDS):
    """Read at most ``limit`` bytes and raise, rather than silently truncate, when the body is longer.

    The socket timeout restarts with every byte received, so a server that sends one at a time could hold a job
    for hours. ``seconds`` limits the whole body."""
    deadline = time.monotonic() + seconds
    data = bytearray()
    while len(data) <= limit:
        # read1 returns what has arrived; read would wait inside one call for the whole chunk.
        chunk = response.read1(min(65536, limit + 1 - len(data)))
        if not chunk:
            break
        data += chunk
        if time.monotonic() > deadline:
            raise FetchError(f"response not finished after {seconds} seconds")
    if len(data) > limit:
        raise FetchError(f"response larger than {limit} bytes")
    return bytes(data)


def open_url(request, timeout=25):
    """urlopen for a public http(s) URL. HTTP errors surface as urllib.error.HTTPError as usual."""
    check_url(request)
    try:
        return OPENER.open(request, timeout=timeout)
    except (http.client.HTTPException, zlib.error, EOFError) as error:
        raise FetchError(f"{type(error).__name__}: {error}") from error


def fetch_bytes(url, headers=None, timeout=25, max_bytes=MAX_BODY_BYTES, max_decoded=MAX_DECOMPRESSED_BYTES, data=None, method=None):
    """GET (or POST) a public URL and return the decoded body, both capped."""
    request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    with open_url(request, timeout) as response:
        body = read_capped(response, max_bytes)
        encoding = (response.headers.get("Content-Encoding") or "").lower()
    return bounded_decompress(body, encoding, max_decoded)


def json_bytes(url, **kwargs):
    import json
    return json.loads(fetch_bytes(url, **kwargs))
