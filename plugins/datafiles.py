"""Shared helpers for the small state files in the data folder.

`write_text` writes to a temporary file with a unique name in the same folder and then swaps it in, so a reader never
sees half a file, two writers never share a temporary file, and a full disk or a stop halfway leaves the old file in
place. An empty state file would otherwise be read as "nothing installed".

`interrupt_running` is for jobs that keep their state in a JSON file: a job that still says "running" when ModLab starts
belonged to the previous process and will never finish.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path


# data/cars/index.json is changed by the scan, by installing per car, by "own copy per car" and by "sound per car"
car_index_lock = threading.RLock()


def write_text(path, text, encoding="utf-8"):
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.part")
    try:
        with open(tmp, "w", encoding=encoding) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


INTERRUPTED = "onderbroken: ModLab is herstart terwijl deze taak liep. Start hem opnieuw."


def interrupt_running(folder):
    """Set every <folder>/*.json with state "running" to "interrupted". Returns the ids that were changed."""
    out = []
    for f in Path(folder).glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(d, dict) or d.get("state") != "running":
                continue
            mtime = f.stat().st_mtime
            d.update(state="interrupted", error=INTERRUPTED, finished=time.time())
            write_text(f, json.dumps(d, indent=1, ensure_ascii=False))
            os.utime(f, (mtime, mtime))     # the lists sort on the modification time
        except (OSError, ValueError):
            continue
        out.append(d.get("id") or f.stem)
    return out


def drop_root(data: Path):
    """`docker compose exec` runs as root: files that root makes in the data folder would lock ModLab itself out.
    A command line tool calls this first, and goes on as the owner of the data folder."""
    if hasattr(os, "geteuid") and os.geteuid() == 0 and data.is_dir():
        st = data.stat()
        if st.st_uid:
            # files of the login that an earlier version of a command left behind as root
            for f in [data / "auth", *(data / "auth").glob("*")]:
                if f.exists() and not f.is_symlink() and f.stat().st_uid == 0:
                    os.lchown(f, st.st_uid, st.st_gid)
            os.setgroups([])
            os.setgid(st.st_gid)
            os.setuid(st.st_uid)
