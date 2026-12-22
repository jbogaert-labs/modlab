"""Which addresses may send FH6 'Data Out' telemetry (UDP) to ModLab, and read the public live telemetry.

The game's protocol has no authentication, so ModLab only accepts packets from the game PC:
- MODLAB_TELEMETRY_FROM: comma-separated addresses or networks (e.g. 192.0.2.10,198.51.100.0/24), or '*' for any;
- otherwise the addresses ModLab already knows for the game PC: the SMB server of the game source
  (data/source.json) and the game PC control host (data/gamepc/config.json or MODLAB_GAMEPC_HOST). Host names are
  resolved in the background, every minute. When a name cannot be resolved, its last known addresses keep counting;
  without those only loopback is accepted, and the page says so.
- loopback is always allowed. When nothing is known (a new installation, or a local game folder) every sender is
  accepted, as before, and the page says so.
"""
from __future__ import annotations

import ipaddress
import json
import os
import socket
import threading
import time
from pathlib import Path

REFRESH_S = 60
RETRY_S = 15          # sooner when a name could not be resolved


def _resolve(name):
    """Addresses of a host name; empty when it cannot be resolved now."""
    try:
        infos = socket.getaddrinfo(name, None, proto=socket.IPPROTO_UDP)
    except (OSError, UnicodeError):
        return []
    out = []
    for *_, sa in infos:
        try:
            n = ipaddress.ip_network(str(sa[0]).split("%")[0], strict=False)
        except ValueError:
            continue
        if n not in out:
            out.append(n)
    return out


def _known_hosts(data: Path):
    hosts = []
    try:
        hosts.append(json.loads((data / "source.json").read_text()).get("server", ""))
    except (OSError, ValueError, AttributeError):
        pass
    try:
        hosts.append(json.loads((data / "gamepc" / "config.json").read_text()).get("host", ""))
    except (OSError, ValueError, AttributeError):
        pass
    hosts.append(os.environ.get("MODLAB_GAMEPC_HOST", ""))
    return [h for h in hosts if h]


class Allow:
    """Allow-list, refreshed in the background. allowed(ip) is cheap and never blocks."""

    def __init__(self, data: Path):
        self.data = Path(data)
        self.nets = None          # None = nothing known: accept every sender
        self.source = "none"
        self.unresolved = []      # names without an address right now
        self._last = {}           # name -> last known addresses
        self._t = 0.0
        self._lock = threading.Lock()
        self.refresh()

    def _nets(self, items):
        """(networks, names that could not be resolved)"""
        out, missing = [], []
        for x in dict.fromkeys(str(i or "").strip() for i in items):
            if not x:
                continue
            try:
                out.append(ipaddress.ip_network(x, strict=False))
                continue
            except ValueError:
                pass
            found = _resolve(x)
            if found:
                self._last[x] = found
            else:
                missing.append(x)
            out += found or self._last.get(x, [])
        return out, missing

    def refresh(self):
        env = os.environ.get("MODLAB_TELEMETRY_FROM", "").strip()
        if env == "*":
            nets, missing, src = None, [], "env:*"
        elif env:
            (nets, missing), src = self._nets(env.split(",")), "env"
        else:
            hosts = _known_hosts(self.data)
            nets, missing, src = None, [], "none"
            if hosts:
                (nets, missing), src = self._nets(hosts), "gamepc"
        with self._lock:
            self.nets, self.source, self.unresolved, self._t = nets, src, missing, time.time()

    def _maybe_refresh(self):
        if time.time() - self._t > (RETRY_S if self.unresolved else REFRESH_S):
            self._t = time.time()
            threading.Thread(target=self.refresh, daemon=True).start()

    def allowed(self, ip: str) -> bool:
        self._maybe_refresh()
        nets = self.nets
        if nets is None:
            return True
        try:
            a = ipaddress.ip_address(str(ip).split("%")[0])
        except ValueError:
            return False
        if a.is_loopback:
            return True
        if getattr(a, "ipv4_mapped", None):
            a = a.ipv4_mapped
        return any(a in n for n in nets)

    def describe(self):
        return {"filter": self.source, "addresses": None if self.nets is None else len(self.nets),
                "unresolved": list(self.unresolved)}
