"""One ModLab per data folder.

ModLab keeps locks, running jobs and "a task is already running" in memory, and its state in small files and a SQLite
database in the data folder. A second ModLab on the same folder (two replicas, active/standby with both running, a
rolling update that overlaps) would mark the first one's jobs as interrupted, let both write to the game PC at the
same time and overwrite each other's state. So the second one refuses to start.

The lock is held by the operating system for as long as the process lives: after a crash or a restart there is nothing
to clean up. Storage without file locks (some network shares) only gives a warning.
"""
from __future__ import annotations

import errno
import os
import sys
import time

FILE = "modlab.lock"
WAIT_S = 15         # a restart may overlap for a moment with the process that is stopping
_held = {}          # folder -> open file; must stay open to keep the lock


class SecondInstance(SystemExit):
    pass


def claim(data, wait_s=None):
    """Take the lock on this data folder, or stop with a clear message. Returns True, or None without file locks."""
    key = str(data.resolve())
    if key in _held:
        return True
    if os.environ.get("MODLAB_INSTANCE_LOCK", "").lower() == "off":     # tests: two apps on one folder, one after the other
        return None
    try:
        import fcntl
    except ImportError:         # not on Windows (development only)
        return None
    f = open(data / FILE, "a+", encoding="utf-8")
    end = time.monotonic() + (WAIT_S if wait_s is None else wait_s)
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError as e:
            if e.errno not in (errno.EWOULDBLOCK, errno.EACCES):
                print(f"[modlab] this storage has no file locks ({e}); make sure only one ModLab uses {key}",
                      file=sys.stderr, flush=True)
                f.close()
                return None
            if time.monotonic() >= end:
                f.close()
                raise SecondInstance(
                    f"[modlab] another ModLab already uses the data folder {key}, so this one stops. Run one ModLab per "
                    "data folder (no replicas; for standby, start the second one only after the first has stopped).")
            time.sleep(0.25)
    f.seek(0)
    f.truncate()
    f.write(f"{os.getpid()}\n")
    f.flush()
    _held[key] = f
    return True
