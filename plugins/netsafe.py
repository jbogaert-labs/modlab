"""Outbound requests to addresses a user typed: only public addresses, re-checked on every redirect and on the
address that was actually connected to (DNS can answer differently between the check and the request).

    from plugins.netsafe import public_get
    with public_get(url, timeout=60) as r: ...

Addresses on the local network that ModLab is meant to reach (Ollama, the AI worker, the game PC) are settings, not
user-typed links, and do not go through this helper.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

from fastapi import HTTPException

MAX_REDIRECTS = 5


REFUSED = "links naar het eigen netwerk zijn niet toegestaan"
GLOBAL_V6 = ipaddress.ip_network("2000::/3")
NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _public(ip: str) -> bool:
    """True for an address on the internet. IPv6 forms that carry an IPv4 address count as that IPv4 address."""
    try:
        a = ipaddress.ip_address(str(ip).split("%")[0])
    except ValueError:
        return False
    if a.version == 6:
        inner = a.ipv4_mapped or a.sixtofour or (a.teredo[1] if a.teredo else None)
        if a in NAT64:
            inner = ipaddress.ip_address(int(a) & 0xFFFFFFFF)
        if inner is not None:
            a = inner
        elif a not in GLOBAL_V6:
            return False
    return a.is_global and not a.is_multicast


def check_public_url(url: str):
    """Raise 400 unless url is plain http(s) without credentials and every address of its host is public."""
    u = urlparse(str(url or ""))
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        raise HTTPException(400, "alleen een gewone http(s)-link")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError):
        raise HTTPException(400, f"{u.hostname} niet gevonden")
    if not infos or not all(_public(i[4][0]) for i in infos):
        raise HTTPException(400, REFUSED)
    return u


def _checked(sock):
    """The connected socket, or 400 (and the socket closed) when it does not end at a public address."""
    try:
        ok = _public(sock.getpeername()[0])
    except (OSError, IndexError, TypeError):
        ok = False
    if not ok:
        sock.close()
        raise HTTPException(400, REFUSED)
    return sock


def _session():
    """requests session that checks the address of every connection right after connecting, before anything is sent.
    It connects directly: through a proxy the real address would be unknown."""
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.connection import HTTPConnection, HTTPSConnection
    from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

    class PublicHTTP(HTTPConnection):
        def _new_conn(self):
            return _checked(super()._new_conn())

    class PublicHTTPS(HTTPSConnection):
        def _new_conn(self):
            return _checked(super()._new_conn())

    class HTTPPool(HTTPConnectionPool):
        ConnectionCls = PublicHTTP

    class HTTPSPool(HTTPSConnectionPool):
        ConnectionCls = PublicHTTPS

    class Adapter(HTTPAdapter):
        def init_poolmanager(self, *a, **k):
            super().init_poolmanager(*a, **k)
            self.poolmanager.pool_classes_by_scheme = {"http": HTTPPool, "https": HTTPSPool}

        def send(self, request, **k):
            k["proxies"] = {}
            return super().send(request, **k)

    s = requests.Session()
    s.mount("http://", Adapter())
    s.mount("https://", Adapter())
    return s


def _get(url, headers, timeout):
    return _session().get(url, stream=True, timeout=timeout, headers=headers or {}, allow_redirects=False)


def public_get(url: str, *, timeout=60, headers=None):
    """GET with stream=True to a public address; redirects are followed by hand and checked again."""
    for _ in range(MAX_REDIRECTS + 1):
        check_public_url(url)
        r = _get(url, headers, timeout)
        if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
            url = urljoin(url, r.headers["location"])
            r.close()
            continue
        return r
    raise HTTPException(502, "te veel doorverwijzingen")
