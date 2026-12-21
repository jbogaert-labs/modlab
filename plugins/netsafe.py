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


def _public(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    return a.is_global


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
        raise HTTPException(400, "links naar het eigen netwerk zijn niet toegestaan")
    return u


def peer_ip(r):
    """Address the response came from, when urllib3 still has the connection (stream=True)."""
    for get in (lambda: r.raw.connection.sock.getpeername()[0],
                lambda: r.raw._connection.sock.getpeername()[0],
                lambda: r.raw._fp.fp.raw._sock.getpeername()[0]):
        try:
            return get()
        except (AttributeError, OSError, TypeError):
            continue
    return None


def public_get(url: str, *, session=None, timeout=60, headers=None):
    """GET with stream=True to a public address; redirects are followed by hand and checked again."""
    import requests
    http = session or requests
    for _ in range(MAX_REDIRECTS + 1):
        check_public_url(url)
        r = http.get(url, stream=True, timeout=timeout, headers=headers or {}, allow_redirects=False)
        ip = peer_ip(r)
        if ip is not None and not _public(ip):
            r.close()
            raise HTTPException(400, "links naar het eigen netwerk zijn niet toegestaan")
        if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
            url = urljoin(url, r.headers["location"])
            r.close()
            continue
        return r
    raise HTTPException(502, "te veel doorverwijzingen")
