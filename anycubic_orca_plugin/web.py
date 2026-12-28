"""HTTP requests without urllib.request.urlopen.

OrcaSlicer asks for permission by URL when a plugin uses urlopen(), and 2.5.3 asks again for every new query string.
http.client reports only the host, so one permission covers all requests to it. (Found by kshensley71.)
"""

from __future__ import annotations

import http.client
import io
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

_REDIRECTS = (301, 302, 303, 307, 308)


def _https_context() -> ssl.SSLContext | None:
    if sys.platform == "darwin" and not ssl.get_default_verify_paths().cafile and os.path.isfile("/etc/ssl/cert.pem"):
        return ssl.create_default_context(cafile="/etc/ssl/cert.pem")
    return None


_SSL_CONTEXT = _https_context()


class Response:
    def __init__(self, status: int, headers: http.client.HTTPMessage, body: bytes) -> None:
        self.status, self.headers, self._body = status, headers, body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "Response":
        return self

    def __exit__(self, *_exc: object) -> None:
        return None


def _connect(url: urllib.parse.SplitResult, timeout: float) -> "tuple[http.client.HTTPConnection, bool]":
    """(connection, True if the request goes to an HTTP proxy that needs the full URL). Uses the system's proxy."""
    secure = url.scheme == "https"
    kw = {"context": _SSL_CONTEXT} if secure and _SSL_CONTEXT is not None else {}
    kind = http.client.HTTPSConnection if secure else http.client.HTTPConnection
    proxy = urllib.request.getproxies().get(url.scheme)
    if proxy and not urllib.request.proxy_bypass(url.hostname or ""):
        via = urllib.parse.urlsplit(proxy if "://" in proxy else f"http://{proxy}")
        if via.hostname and via.scheme in ("http", "https") and not via.username:
            conn = kind(via.hostname, via.port or 80, timeout=timeout, **kw)
            if secure:
                conn.set_tunnel(url.hostname or "", url.port or 443)
            return conn, not secure
    return kind(url.hostname or "", url.port, timeout=timeout, **kw), False


def http_open(req: urllib.request.Request, timeout: float = 15.0) -> Response:
    """Send the request and read the whole answer. Raises HTTPError for a status of 400 and above, like urlopen()."""
    address = req.full_url
    headers = dict(req.header_items())
    if req.data is not None and not req.has_header("Content-type"):
        headers["Content-Type"] = "application/x-www-form-urlencoded"  # as urlopen() does
    for _ in range(4):
        url = urllib.parse.urlsplit(address)
        if url.scheme not in ("http", "https") or not url.hostname:
            raise ValueError("Only http and https addresses are supported.")
        target = urllib.parse.urlunsplit(("", "", url.path or "/", url.query, ""))
        conn, full = _connect(url, timeout)
        try:
            conn.request(req.get_method(), f"http://{url.netloc}{target}" if full else target, body=req.data,
                         headers={**headers, "Connection": "close"})
            resp = conn.getresponse()
            status, reason, got, body = resp.status, resp.reason, resp.headers, resp.read()
        finally:
            conn.close()
        if status in _REDIRECTS and req.get_method() == "GET" and got.get("Location"):
            following = urllib.parse.urljoin(address, got["Location"])
            if urllib.parse.urlsplit(following)[:2] != url[:2]:  # the sign-in token stays with its host
                headers = {k: v for k, v in headers.items() if k.lower() != "xx-token"}
            address = following
            continue
        if status >= 300:
            raise urllib.error.HTTPError(address, status, reason, got, io.BytesIO(body))
        return Response(status, got, body)
    raise urllib.error.URLError("Too many redirects")


class PermissionGate:
    """When a background task may try again after OrcaSlicer blocked it.

    OrcaSlicer blocks the first try and asks the user meanwhile. After "Yes" the next try works; after "No" every try
    asks again. So there are a few tries, further and further apart, and then none until the user does something.
    """

    WAITS = (3.0, 8.0, 20.0, 60.0)

    def __init__(self) -> None:
        self._denied, self._since = 0, 0.0

    def denied(self) -> None:
        self._denied, self._since = self._denied + 1, time.monotonic()

    def allowed(self) -> None:
        self._denied = 0

    @property
    def closed(self) -> bool:
        return self._denied > len(self.WAITS)

    def ready(self) -> bool:
        return not self._denied or not self.closed and time.monotonic() - self._since >= self.WAITS[self._denied - 1]
