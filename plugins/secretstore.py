"""Small secrets at rest (TOTP secret of the login, SMB password of the game source), encrypted with Fernet.

The key is the same one the AI assistant and the mod catalogue use: MODLAB_SECRET_KEY (recommended, the installer
generates it in .env, so a copy of the data folder alone is not enough) or <data>/ai/secret.key. Both are tried when
decrypting, so moving from the file key to MODLAB_SECRET_KEY later keeps existing values readable; new values are
encrypted with MODLAB_SECRET_KEY when it is set.

Stored values look like ``enc:v1:<fernet token>``. Older plain values are still read, and rewritten encrypted the next
time they are saved.
"""
from __future__ import annotations

import os
from pathlib import Path

PREFIX = "enc:v1:"
_told = set()


def env_key():
    """MODLAB_SECRET_KEY as bytes, or None when it is empty or not a valid Fernet key. An invalid key is not used at
    all: ModLab then works with the key file, as if it was empty, and says so in the log and on the page."""
    env = os.environ.get("MODLAB_SECRET_KEY", "").strip()
    if not env:
        return None
    from cryptography.fernet import Fernet
    try:
        Fernet(env.encode())
        return env.encode()
    except ValueError:
        if env not in _told:
            _told.add(env)
            print("WARNING: MODLAB_SECRET_KEY is not a valid key and is NOT used; stored passwords and keys are "
                  "encrypted with the key file in the data folder instead. Make a key with: python3 -c \"import base64,"
                  "os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())\"", flush=True)
        return None


def env_key_state() -> str:
    """'ok', 'empty' or 'invalid'."""
    return "ok" if env_key() else "invalid" if os.environ.get("MODLAB_SECRET_KEY", "").strip() else "empty"


class Box:
    def __init__(self, data_dir: Path):
        from cryptography.fernet import Fernet, MultiFernet
        keys = []
        env = env_key()
        if env:
            keys.append(Fernet(env))
        folder = Path(data_dir) / "ai"
        f = folder / "secret.key"
        if not keys and not f.is_file():
            folder.mkdir(parents=True, exist_ok=True)
            try:
                fd = os.open(str(f), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as fh:
                    fh.write(Fernet.generate_key())
            except FileExistsError:
                pass
        if f.is_file():
            try:
                keys.append(Fernet(f.read_bytes().strip()))
            except ValueError:
                pass
        if not keys:
            raise RuntimeError("no usable key for secrets (MODLAB_SECRET_KEY or data/ai/secret.key)")
        self._first, self._all = keys[0], MultiFernet(keys)

    def seal(self, plain: str) -> str:
        return PREFIX + self._first.encrypt(str(plain).encode()).decode()

    def open(self, stored) -> str | None:
        """Plain text of a stored value; old plain values are returned as they are, None when it cannot be read."""
        if not isinstance(stored, str):
            return None
        if not stored.startswith(PREFIX):
            return stored
        from cryptography.fernet import InvalidToken
        try:
            return self._all.decrypt(stored[len(PREFIX):].encode()).decode()
        except (InvalidToken, ValueError):
            return None


def sealed(stored) -> bool:
    return isinstance(stored, str) and stored.startswith(PREFIX)
