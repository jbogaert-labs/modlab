"""Short memory for folder listings on the game PC (SMB).

One page asks for the same few folders dozens of times (every path is looked up name by name, and every call checks
again whether the game folder is there), and one listing costs four round trips. A listing is therefore kept for a
few seconds, shared by all requests. Anything ModLab itself writes, renames or removes clears it at once (changed()),
so only a change made on the game PC itself can be seen up to TTL seconds later.
Requests that ask for the same folder at the same time wait for one answer, also when that answer is an error; errors
are not kept.

Also counts the SMB calls per web request for the Server-Timing header (visible in the browser's network tab)."""
from __future__ import annotations

import contextvars
import os
import threading
import time
from concurrent.futures import Future

try:
    TTL = max(0.0, float(os.environ.get("MODLAB_DIR_CACHE_S") or 5))
except ValueError:
    TTL = 5.0
MAX = 500            # folders kept

_lock = threading.Lock()
_done = {}           # key -> (time, listing)
_busy = {}           # key -> Future of the listing that is being read
_generation = 0      # goes up with every change; a listing that started before a change is not kept


def get(key, read):
    """The listing for key: remembered, being read by another request, or read now with read()."""
    if TTL <= 0:
        return read()
    with _lock:
        hit = _done.get(key)
        if hit and time.monotonic() - hit[0] < TTL:
            count("cached")
            return list(hit[1])
        fut = _busy.get(key)
        mine = fut is None
        if mine:
            fut = _busy[key] = Future()
        gen = _generation
    if not mine:
        count("cached")
        return list(fut.result())
    try:
        out = read()
    except BaseException as e:
        with _lock:
            if _busy.get(key) is fut:
                del _busy[key]
        fut.set_exception(e)
        raise
    with _lock:
        if _busy.get(key) is fut:
            del _busy[key]
        if gen == _generation:
            if len(_done) >= MAX:
                _done.clear()
            _done[key] = (time.monotonic(), out)
    fut.set_result(out)
    return list(out)


def changed():
    """Something on the game PC was (or may have been) changed: forget every listing, also those still being read."""
    global _generation
    with _lock:
        _generation += 1
        _done.clear()
        _busy.clear()


# ------------------------------------------------------------------ Server-Timing
_stats = contextvars.ContextVar("modlab_smb_stats", default=None)


def count(what, seconds=0.0):
    s = _stats.get()
    if s is not None:
        s[what] = s.get(what, 0) + 1
        s["time"] = s.get("time", 0.0) + seconds


class ServerTiming:
    """ASGI middleware: 'Server-Timing: smb;dur=<ms>;desc="<calls to the game PC>, <answered from memory>"' on every
    answer that needed the game PC."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        stats = {}
        token = _stats.set(stats)

        async def send2(msg):
            if msg["type"] == "http.response.start" and stats:
                text = (f'smb;dur={stats.get("time", 0.0) * 1000:.0f};desc="{stats.get("calls", 0)} calls, '
                        f'{stats.get("cached", 0)} from memory"')
                msg = {**msg, "headers": [*msg.get("headers", []), (b"server-timing", text.encode())]}
            await send(msg)
        try:
            await self.app(scope, receive, send2)
        finally:
            _stats.reset(token)
