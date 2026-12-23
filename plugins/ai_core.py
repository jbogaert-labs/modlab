"""Kern van de AI-assistent: sleutelopslag, providers (Ollama / cloud), GPU-venster en wachtrij.

Ontwerpregels:
  * ModLab mag nooit vastlopen als de AI-server uit staat: elke aanroep heeft een korte connect-timeout,
    de bereikbaarheid wordt kort gecachet en taken draaien in een eigen thread, nooit in een HTTP-handler.
  * Een cloud-sleutel staat versleuteld op schijf (Fernet), wordt nooit teruggegeven of gelogd: alleen de laatste
    4 tekens zijn zichtbaar.
  * De GPU wordt gedeeld met gamen: GPU-taken (Ollama, worker) wachten in de wachtrij tot het GPU-venster open is,
    niet gepauzeerd is en de AI-server bereikbaar is. Er draait er altijd maar één tegelijk.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from plugins import datafiles

CONNECT_TIMEOUT = float(os.environ.get("MODLAB_AI_CONNECT_S", "1.5"))
DEFAULT_NUM_CTX = 8192
LLM_TIMEOUT = float(os.environ.get("MODLAB_AI_LLM_S", "180"))
DEFAULT_NUM_PREDICT = 1500
HEALTH_TTL = 10.0

DEFAULT_OLLAMA = os.environ.get("MODLAB_OLLAMA_URL") or "http://host.docker.internal:11434"
DEFAULT_WORKER = os.environ.get("MODLAB_AI_WORKER_URL", "") or os.environ.get("MODLAB_UPSCALE_URL", "")

PLUGINS = ("reshade", "audio", "textures", "audio_clean", "settings")
URL_RE = re.compile(r"https?://[A-Za-z0-9._:\[\]-]+(/[A-Za-z0-9._/-]*)?")


class AIUnavailable(Exception):
    """De gekozen AI (Ollama, cloud of worker) is nu niet bereikbaar."""


class AITimeout(RuntimeError):
    """De AI is bereikbaar maar antwoordde niet op tijd: de taak mislukt zichtbaar (niet stil herhalen)."""


class AIBusy(Exception):
    """De AI is bereikbaar maar kan nu niet (bv. te weinig vrij VRAM): de taak gaat terug in de wachtrij."""


# ------------------------------------------------------------------ sleutelopslag
class SecretBox:
    """Versleutelt kleine geheimen (API-sleutels) met Fernet.

    De sleutel komt uit MODLAB_SECRET_KEY (aanbevolen: in .env, dan is een kopie van de datamap alleen niet genoeg)
    of uit <data>/ai/secret.key (aangemaakt met rechten 600)."""

    def __init__(self, folder: Path):
        from cryptography.fernet import Fernet, MultiFernet
        from plugins.secretstore import env_key
        env = env_key()     # ongeldige sleutel: melding in het log, terugvallen op het bestand
        f = folder / "secret.key"
        if env:             # wat nog met het bestand versleuteld is, blijft leesbaar
            keys = [Fernet(env)]
            try:
                keys.append(Fernet(f.read_bytes().strip()))
            except (OSError, ValueError):
                pass
            self._f = MultiFernet(keys)
            return
        if not f.is_file():
            folder.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(f), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(Fernet.generate_key())
        key = f.read_bytes().strip()
        self._f = Fernet(key)

    def enc(self, plain: str) -> str:
        return self._f.encrypt(plain.encode()).decode()

    def dec(self, token: str) -> str:
        from cryptography.fernet import InvalidToken
        try:
            return self._f.decrypt(token.encode()).decode()
        except (InvalidToken, ValueError):
            return ""


def last4(s: str) -> str:
    return ("…" + s[-4:]) if s else ""


def scrub(msg: str, *secrets: str) -> str:
    """Haal geheimen uit een foutmelding (voor het geval een server de sleutel terugstuurt)."""
    msg = str(msg)
    for s in secrets:
        if s and len(s) >= 6:
            msg = msg.replace(s, "***")
    return re.sub(r"(sk-[A-Za-z0-9_-]{6})[A-Za-z0-9_-]+", r"\1***", msg)


# ------------------------------------------------------------------ JSON uit een modelantwoord
def extract_json(text: str):
    """Eerste JSON-object uit een antwoord (ook als het model er tekst of ```json omheen zet)."""
    text = (text or "").strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except ValueError:
            pass
    start = text.find("{")
    while start >= 0:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:                 # dit teken hoort bij de backslash ervoor
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:i + 1])
                    except ValueError:
                        break
        start = text.find("{", start + 1)
    raise ValueError("het model gaf geen geldige JSON terug")


# ------------------------------------------------------------------ GPU-venster
def _hm(s: str) -> int:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", (s or "").strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError("tijd als UU:MM")
    return int(m.group(1)) * 60 + int(m.group(2))


def parse_minutes(spec: str) -> list[tuple[int, int]]:
    """'15-20,35-45' -> [(15, 20), (35, 45)]: minuten van elk uur, einde niet inbegrepen (60 = tot het volle uur).
    Een bereik mag over het volle uur lopen: '55-5'."""
    out = []
    for part in (spec or "").replace(" ", "").split(","):
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,2})-(\d{1,2})", part)
        if not m:
            raise ValueError("minuten als 15-20,35-45")
        a, b = int(m.group(1)), int(m.group(2))
        if a > 59 or b > 60 or a == b:
            raise ValueError("minuten tussen 0 en 60, begin en einde verschillend")
        out.append((a, b))
    if not out:
        raise ValueError("geef minstens één bereik, bv. 15-20")
    return out


def window_open(win: dict, now: float | None = None) -> tuple[bool, str]:
    """(open?, reden). win = {mode: always|hours|minutes|never, start: 'UU:MM', end: 'UU:MM', minutes: '15-20,35-45',
    paused: bool}. 'hours' mag over middernacht lopen (bv. 01:00-17:00 of 23:00-07:00); 'minutes' geldt elk uur
    (gedeelde GPU met vaste tijdsloten per dienst)."""
    win = win or {}
    if win.get("paused"):
        return False, "paused"
    mode = win.get("mode", "always")
    if mode == "never":
        return False, "never"
    t = time.localtime(now if now is not None else time.time())
    if mode == "minutes":
        try:
            slots = parse_minutes(win.get("minutes", ""))
        except ValueError:
            return False, "outside"
        m = t.tm_min
        inside = any((a <= m < b) if a < b else (m >= a or m < b) for a, b in slots)
        return (True, "") if inside else (False, "outside")
    if mode != "hours":
        return True, ""
    cur = t.tm_hour * 60 + t.tm_min
    try:
        a, b = _hm(win.get("start", "00:00")), _hm(win.get("end", "23:59"))
    except ValueError:
        return True, ""
    inside = (a <= cur < b) if a <= b else (cur >= a or cur < b)
    return (True, "") if inside else (False, "outside")


# ------------------------------------------------------------------ HTTP
def _req():
    import requests
    return requests


def http_json(method, url, *, timeout=None, **kw):
    """HTTP met korte connect-timeout. Gooit AIUnavailable als de host niet antwoordt."""
    rq = _req()
    read_s = timeout or 10
    try:
        r = rq.request(method, url, timeout=(CONNECT_TIMEOUT, read_s), **kw)
    except rq.ReadTimeout:  # wel verbonden, maar geen antwoord op tijd: geen 'niet bereikbaar'
        raise AITimeout(f"geen antwoord binnen {int(read_s)} s") from None
    except (rq.ConnectionError, rq.Timeout) as e:
        raise AIUnavailable(f"{type(e).__name__}") from None
    return r


class Health:
    """Kort gecachete bereikbaarheid per adres, zodat pagina's niet telkens 2,5 s wachten."""

    def __init__(self):
        self._c, self._lock = {}, threading.Lock()

    def get(self, key, fn, fresh=False):
        with self._lock:
            hit = self._c.get(key)
        if hit and not fresh and time.time() - hit[0] < HEALTH_TTL:
            return hit[1]
        try:
            val = fn()
        except AIUnavailable:
            val = {"ok": False, "reachable": False}
        except Exception as e:  # nooit een pagina laten crashen op een statuscheck
            val = {"ok": False, "reachable": False, "error": f"{type(e).__name__}"}
        with self._lock:
            self._c[key] = (time.time(), val)
        return val

    def forget(self, key=None):
        with self._lock:
            if key is None:
                self._c.clear()
            else:
                self._c.pop(key, None)


# ------------------------------------------------------------------ providers
def ollama_health(url):
    r = http_json("GET", url.rstrip("/") + "/api/tags", timeout=5)
    if r.status_code != 200:
        return {"ok": False, "reachable": True, "status": r.status_code}
    models = [m.get("name") for m in (r.json().get("models") or []) if m.get("name")]
    return {"ok": True, "reachable": True, "models": sorted(models)}


def ollama_ps(url):
    r = http_json("GET", url.rstrip("/") + "/api/ps", timeout=5)
    if r.status_code != 200:
        return []
    return [{"name": m.get("name"), "vram": m.get("size_vram"), "until": m.get("expires_at")}
            for m in (r.json().get("models") or [])]


def ollama_unload(url, model):
    r = http_json("POST", url.rstrip("/") + "/api/generate", json={"model": model, "keep_alive": 0}, timeout=30)
    return r.status_code == 200


def ollama_pull(url, model):
    r = http_json("POST", url.rstrip("/") + "/api/pull", json={"model": model, "stream": False}, timeout=3600)
    if r.status_code != 200:
        raise RuntimeError(f"Ollama gaf {r.status_code}: {r.text[:200]}")
    return r.json()


def chat(provider: dict, model: str, system: str, user: str, *, key: str = "", want_json=True,
         temperature=0.3, max_tokens=2500) -> str:
    """Eén chatbeurt. provider = {type: ollama|openai|anthropic, url}. Geeft de tekst van het antwoord."""
    typ = provider.get("type", "ollama")
    url = (provider.get("url") or "").rstrip("/")
    if not model:
        raise ValueError("geen model gekozen")
    if typ == "ollama":
        # num_ctx: Ollama knipt anders af op 2048 tokens (dan valt het JSON-schema weg);
        # think: false: denkmodellen (qwen3.x) zetten hun antwoord anders in message.thinking
        # num_predict: bovengrens op de antwoordlengte, zodat een taak niet minutenlang blijft doorschrijven
        body = {"model": model, "stream": False, "keep_alive": provider.get("keep_alive", "5m"), "think": False,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "options": {"temperature": temperature,
                            "num_ctx": int(provider.get("num_ctx") or DEFAULT_NUM_CTX),
                            "num_predict": int(provider.get("num_predict") or DEFAULT_NUM_PREDICT)}}
        if want_json:
            body["format"] = "json"
        tmo = float(provider.get("timeout_s") or LLM_TIMEOUT)
        try:
            r = http_json("POST", url + "/api/chat", json=body, timeout=tmo)
            if r.status_code == 400 and "think" in r.text.lower():  # oudere Ollama of model zonder denkmodus
                body.pop("think", None)
                r = http_json("POST", url + "/api/chat", json=body, timeout=tmo)
        except AITimeout:
            raise AITimeout(f"Ollama ({model}) antwoordde niet binnen {int(tmo)} s; de taak is afgebroken. "
                            "Probeer een kleiner model, of verhoog de time-out op de AI-pagina.") from None
        if r.status_code != 200:
            raise RuntimeError(f"Ollama gaf {r.status_code}: {r.text[:200]}")
        msg = r.json().get("message") or {}
        return msg.get("content") or msg.get("thinking") or ""
    if not key:
        raise ValueError("geen API-sleutel ingesteld voor de cloud-provider")
    if typ == "anthropic":
        r = http_json("POST", (url or "https://api.anthropic.com") + "/v1/messages",
                      headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                      json={"model": model, "max_tokens": max_tokens, "temperature": temperature, "system": system,
                            "messages": [{"role": "user", "content": user}]}, timeout=LLM_TIMEOUT)
        if r.status_code != 200:
            raise RuntimeError(scrub(f"cloud gaf {r.status_code}: {r.text[:200]}", key))
        return "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
    if typ == "openai":
        body = {"model": model, "temperature": temperature, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if want_json:
            body["response_format"] = {"type": "json_object"}
        r = http_json("POST", (url or "https://api.openai.com/v1") + "/chat/completions",
                      headers={"Authorization": f"Bearer {key}"}, json=body, timeout=LLM_TIMEOUT)
        if r.status_code != 200:
            raise RuntimeError(scrub(f"cloud gaf {r.status_code}: {r.text[:200]}", key))
        return r.json()["choices"][0]["message"]["content"]
    raise ValueError(f"onbekend providertype {typ}")


def cloud_health(provider: dict, key: str):
    if not key:
        return {"ok": False, "reachable": None, "configured": False}
    typ, url = provider.get("type"), (provider.get("url") or "").rstrip("/")
    if typ == "anthropic":
        r = http_json("GET", (url or "https://api.anthropic.com") + "/v1/models",
                      headers={"x-api-key": key, "anthropic-version": "2023-06-01"}, timeout=8)
    else:
        r = http_json("GET", (url or "https://api.openai.com/v1") + "/models",
                      headers={"Authorization": f"Bearer {key}"}, timeout=8)
    return {"ok": r.status_code == 200, "reachable": True, "configured": True, "status": r.status_code}


_worker_url = ""         # address of the default worker
_worker_tokens = {}      # worker address -> its own saved key
_env_urls = set()        # addresses that may get MODLAB_AI_WORKER_TOKEN, next to the ones from the environment


def norm_url(url):
    """Address in one spelling, so that 'http://Host:80/' and 'http://host' are the same worker."""
    try:
        u = urlparse(str(url or "").strip())
        port = u.port or {"http": 80, "https": 443}.get(u.scheme)
    except ValueError:
        return ""
    return f"{u.scheme}://{(u.hostname or '').lower()}:{port}{u.path.rstrip('/')}" if u.hostname else ""


def env_worker_token():
    return os.environ.get("MODLAB_AI_WORKER_TOKEN", "").strip()


def env_worker_urls():
    """Worker addresses from the environment: MODLAB_AI_WORKER_TOKEN belongs to these."""
    return {norm_url(os.environ.get(k)) for k in ("MODLAB_AI_WORKER_URL", "MODLAB_UPSCALE_URL")} - {""}


def set_worker_keys(default, tokens: dict, env_urls=()):
    """The default worker, the saved key per worker address, and the addresses MODLAB_AI_WORKER_TOKEN is meant for.
    A key is only sent to its own address."""
    global _worker_url, _worker_tokens, _env_urls
    _worker_url = norm_url(default)
    _worker_tokens = {norm_url(u): t.strip() for u, t in tokens.items() if norm_url(u) and t and t.strip()}
    _env_urls = {norm_url(u) for u in env_urls} - {""}


def worker_key(url=None):
    """(key, where it comes from: 'own', 'env' or '') for a worker address; without an address: the default worker."""
    u = _worker_url if url is None else norm_url(url)
    if _worker_tokens.get(u):
        return _worker_tokens[u], "own"
    if u and env_worker_token() and u in (_env_urls | env_worker_urls()):
        return env_worker_token(), "env"
    return "", ""


def worker_headers(url=None):
    """Header with the key of the worker at this address; empty when ModLab has no key for that address."""
    t = worker_key(url)[0]
    return {"Authorization": "Bearer " + t} if t else {}


def worker_refused(r):
    """The worker answered but does not accept ModLab's key: waiting does not help, so not a 502/503."""
    return r.status_code in (401, 403)


WORKER_KEY_MSG = "AI-worker weigert de sleutel: zet dezelfde AI_WORKER_TOKEN op de worker en in ModLab"


def prepare_worker(url, model="", tile=0, prefer=""):
    """A worker forgets its model and tile size when it restarts, so compare them with the saved choice right before a
    task and set what differs. prefer: a model this one task likes better, if the worker has it. Raises AIUnavailable
    (away, try again later) or ValueError (waiting does not help). Workers without a tile setting keep their own."""
    if not (model or tile or prefer):
        return
    url = url.rstrip("/")
    norm = lambda n: str(n or "").replace("\\", "/")  # noqa: E731 - a Windows worker reports backslashes

    def call(method, path, **kw):
        try:
            r = http_json(method, url + path, timeout=kw.pop("timeout", 60), headers=worker_headers(url), **kw)
        except AITimeout as e:
            raise AIUnavailable(str(e)) from None
        if worker_refused(r):
            raise ValueError(WORKER_KEY_MSG)
        if r.status_code in (502, 503, 504):
            raise AIUnavailable(f"worker gaf {r.status_code}")
        return r

    r = call("GET", "/health", timeout=10)
    try:
        now = r.json()
    except ValueError:
        raise AIUnavailable("worker gaf geen geldig antwoord")
    for want in dict.fromkeys((prefer, model)):
        if not want:
            continue
        if norm(now.get("model")) == norm(want) or call("POST", "/model", json={"name": want}).status_code == 200:
            break
        if want == model:
            raise ValueError(f"de AI-worker kan het gekozen model niet gebruiken: {model}")
    if tile and "tile" in now and now["tile"] != tile:
        r = call("POST", "/tile", json={"tile": tile})
        if r.status_code != 200:
            raise ValueError(f"de AI-worker weigert de tegelgrootte: {tile}")


def worker_health(url):
    r = http_json("GET", url.rstrip("/") + "/health", timeout=5, headers=worker_headers(url))
    info = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    return {"ok": r.status_code == 200 and bool(info.get("ok", True)), "reachable": True, "info": info}


# ------------------------------------------------------------------ wachtrij
class Queue:
    """Eenvoudige wachtrij met één uitvoerder. Taken: {id, kind, label, gpu, status, ...}.

    status: queued -> waiting (venster dicht / AI niet bereikbaar) -> running -> done | failed | cancelled.
    Een taak met gpu=True draait alleen als het GPU-venster open is (of 'now' is gezet) en de host bereikbaar is.
    De toestand staat in <data>/ai/queue.json zodat de lijst een herstart overleeft: wachtende taken gaan gewoon door,
    alleen een taak die liep wordt interrupted. Gaat de AI tijdens een taak weg of is hij bezet, dan wacht de taak
    telkens langer voor de volgende poging ("next"); valt de AI MAX_TRIES keer weg, dan is de taak mislukt."""

    MAX_WAIT = float(os.environ.get("MODLAB_AI_MAX_WAIT_S", str(12 * 3600)))
    POLL = 5.0
    KEEP = 200          # zoveel afgelopen taken blijven in de lijst; wachtende taken tellen niet mee
    MAX_TRIES = 8
    RETRY_S, RETRY_MAX_S = 15.0, 900.0
    OPEN = ("queued", "waiting", "running")

    def __init__(self, file: Path, window_fn, ready_fn, handlers: dict):
        self.file, self.window_fn, self.ready_fn, self.handlers = file, window_fn, ready_fn, handlers
        self.lock = threading.RLock()
        self.gpu_lock = threading.Lock()     # ook gebruikt door fh6_textures (AI-opschaling)
        self.wake = threading.Event()
        self.jobs = []
        self._load()
        self._t = None

    # opslag
    def _load(self):
        try:
            jobs = json.loads(self.file.read_text())
        except (OSError, ValueError):
            jobs = []
        self.jobs = [j for j in jobs if isinstance(j, dict) and j.get("id")] if isinstance(jobs, list) else []
        for j in self.jobs:
            if j.get("status") == "running" or (j.get("status") in self.OPEN and j.get("kind") not in self.handlers):
                j["status"], j["error"] = "interrupted", "ModLab is herstart; start de taak opnieuw."
                j["finished"] = time.time()

    def _save(self):
        with self.lock:
            done = [j["id"] for j in self.jobs if j["status"] not in self.OPEN]
            drop = set(done[:-self.KEEP])
            self.jobs = [j for j in self.jobs if j["id"] not in drop]
            datafiles.write_text(self.file, json.dumps(self.jobs, indent=1))

    def _note(self):
        """Zoals _save, maar een volle schijf houdt de taak zelf niet tegen; de volgende keer lukt het opslaan weer."""
        try:
            self._save()
        except OSError as e:
            print(f"[modlab] AI queue not saved: {type(e).__name__}", flush=True)

    def start(self):
        if self._t is None:
            self._t = threading.Thread(target=self._loop, name="ai-queue", daemon=True)
            self._t.start()

    # bediening
    def add(self, kind, label, params, *, gpu=True, now=False, target="", jid=None):
        if kind not in self.handlers:
            raise ValueError(f"onbekende taaksoort {kind}")
        j = {"id": jid or uuid.uuid4().hex[:12], "kind": kind, "label": str(label)[:160], "params": params, "gpu": bool(gpu),
             "target": target, "now": bool(now), "status": "queued", "reason": "", "created": time.time(),
             "started": None, "finished": None, "result": None, "error": None}
        with self.lock:
            self.jobs.append(j)
            self._save()
        self.wake.set()
        return self.public(j)

    def get(self, jid):
        with self.lock:
            return next((j for j in self.jobs if j["id"] == jid), None)

    def public(self, j):
        if j is None:
            return None
        out = {k: v for k, v in j.items() if k != "params"}
        out["position"] = self.position(j["id"])
        return out

    def position(self, jid):
        with self.lock:
            pend = [j["id"] for j in self.jobs if j["status"] in ("queued", "waiting")]
        return pend.index(jid) + 1 if jid in pend else 0

    def list(self):
        with self.lock:
            return [self.public(j) for j in reversed(self.jobs)]

    def cancel(self, jid):
        with self.lock:
            j = self.get(jid)
            if not j or j["status"] not in ("queued", "waiting"):
                return False
            j["status"], j["finished"] = "cancelled", time.time()
            self._save()
        return True

    def run_now(self, jid):
        with self.lock:
            j = self.get(jid)
            if not j or j["status"] not in ("queued", "waiting"):
                return False
            j["now"] = True
            j.pop("next", None)
            self._save()
        self.wake.set()
        return True

    def clear_finished(self):
        with self.lock:
            self.jobs = [j for j in self.jobs if j["status"] in self.OPEN]
            self._save()

    # uitvoeren
    def _pick(self):
        """Eerste taak die nu mag draaien, al op running gezet; zet de reden bij taken die moeten wachten.
        ready_fn vraagt het aan de AI-server en kan seconden duren. Dat gebeurt buiten het slot, zodat de lijst en
        annuleren blijven werken; daarna telt een taak alleen als hij nog steeds wacht."""
        with self.lock:
            pending = [j for j in self.jobs if j["status"] in ("queued", "waiting")]
        for j in pending:
            now = time.time()
            if j.get("next", 0) > now and now - j["created"] <= self.MAX_WAIT:
                continue                     # de reden van de vorige poging blijft staan
            reason = ""
            if j["gpu"] and not j.get("now"):
                ok, why = self.window_fn()
                if not ok:
                    reason = {"paused": "gepauzeerd", "outside": "buiten GPU-venster",
                              "never": "GPU-taken staan uit"}.get(why, why)
            late = now - j["created"] > self.MAX_WAIT
            if not reason and not late:
                ok, why = self.ready_fn(j)
                if not ok:
                    reason = why or "AI niet bereikbaar"
            with self.lock:
                if j["status"] not in ("queued", "waiting"):
                    continue                 # ondertussen geannuleerd
                if late:
                    j["status"], j["error"], j["finished"] = "failed", "te lang gewacht op de AI", now
                elif reason:
                    if j["status"] == "waiting" and j["reason"] == reason:
                        continue
                    j["status"], j["reason"] = "waiting", reason
                else:
                    j["status"], j["reason"], j["started"] = "running", "", time.time()
                    j.pop("next", None)
                    self._note()
                    return j
                self._note()
        return None

    def _again(self, j, reason, count=False):
        """Terug in de wachtrij, met een pauze die telkens verdubbelt."""
        with self.lock:
            j["tries"] = j.get("tries", 0) + 1
            j["lost"] = j.get("lost", 0) + count
            if j["lost"] >= self.MAX_TRIES:
                j["status"], j["error"] = "failed", f"AI viel {j['lost']} keer weg tijdens deze taak"
                return
            j["status"], j["reason"], j["started"] = "waiting", reason, None
            j["next"] = time.time() + min(self.RETRY_S * 2 ** min(j["tries"] - 1, 20), self.RETRY_MAX_S)

    def run_one(self):
        """Draai hoogstens één taak (ook bruikbaar in tests). -> taak of None."""
        j = self._pick()
        if j is None:
            return None
        try:
            if j["gpu"]:
                with self.gpu_lock:
                    res = self.handlers[j["kind"]](j)
            else:
                res = self.handlers[j["kind"]](j)
            with self.lock:
                j["status"], j["result"] = "done", res
        except AIUnavailable:                # host viel weg tijdens de taak
            self._again(j, "AI niet bereikbaar", count=True)
        except AIBusy as e:
            self._again(j, str(e)[:200])
        except Exception as e:
            with self.lock:
                j["status"], j["error"] = "failed", f"{type(e).__name__}: {str(e)[:300]}"
        with self.lock:
            if j["status"] != "waiting":
                j["finished"] = time.time()
            self._note()
        return j

    def _loop(self):
        while True:
            try:
                j = self.run_one()
            except Exception:
                j = None
            if j is None or j["status"] == "waiting":
                self.wake.wait(self.POLL)
                self.wake.clear()
