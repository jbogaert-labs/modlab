"""1-regel-installatie (docs/install.sh, docs/install.ps1), compose.yaml en README.

Draait install.sh met een nep-docker in een tijdelijke map: .env wordt aangemaakt (600, geldige Fernet-sleutel)
en bij een tweede run NIET overschreven. shellcheck/pwsh worden alleen gebruikt als ze geïnstalleerd zijn.
"""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAILS: list[str] = []


class FakeModLab(BaseHTTPRequestHandler):
    status = 200

    def do_GET(self):
        self.send_response(self.status)
        self.end_headers()

    def log_message(self, *a):
        pass


def check(name, cond, detail=""):
    print(("OK   " if cond else "FOUT ") + name + ("" if cond else f"  -> {detail}"))
    if not cond:
        FAILS.append(name)


sh = (ROOT / "docs/install.sh").read_text()
ps = (ROOT / "docs/install.ps1").read_text()
compose = (ROOT / "compose.yaml").read_text()
readme = (ROOT / "README.md").read_text()
docs_en = (ROOT / "docs/install.md").read_text()
docs_nl = (ROOT / "docs/install.nl.md").read_text()

# geen interne adressen in publieke bestanden
internal = re.compile(r"192\.168\.|10\.\d+\.\d+\.\d+|\.151\b|\bCT ?1\d\d\b|\.lan\b|jbogaert\.be(?!/)|(?<!docs\.)jbogaert\.be")
for name, text in [("install.sh", sh), ("install.ps1", ps), ("compose.yaml", compose), ("docs/install.md", docs_en),
                   ("docs/install.nl.md", docs_nl)]:
    m = internal.search(text)
    check(f"{name}: geen interne IP's/hostnamen", m is None, m and m.group(0))
check("README: alleen docs.jbogaert.be", all(m.start() >= 5 and readme[m.start() - 5:m.start()] == "docs."
                                             for m in re.finditer(r"jbogaert\.be", readme)))

# vereisten: scripts en tabellen gebruiken dezelfde waarden
check("install.sh minimum/aanbevolen", all(s in sh for s in ("MIN_CPUS=2", "REC_CPUS=4", "MIN_RAM_MB=512",
                                                              "REC_RAM_MB=2048", "MIN_DISK_GB=5", "REC_DISK_GB=20")))
check("install.ps1 minimum/aanbevolen", all(s in ps for s in ("$MinCpus = 2", "$RecCpus = 4", "$MinRamGB = 4",
                                                               "$RecRamGB = 8", "$MinDiskGB = 5", "$RecDiskGB = 20")))
for name, text in [("install.md", docs_en), ("install.nl.md", docs_nl)]:
    check(f"{name}: vereistentabel", all(s in text for s in ("| 512 MB | 2 GB", "| 4 GB | 8 GB |", "| 5 GB | 20 GB",
                                                            "Compose v2", "WSL 2", "| 20 GB (", "| 50 GB |")))

# verwijderen, minimale Debian, Proxmox LXC
for name, text in [("install.md", docs_en), ("install.nl.md", docs_nl)]:
    check(f"{name}: verwijderen", all(t in text for t in ("docker compose down --rmi all", "uninstall-gamepc.bat", "rm -rf /opt/modlab")))
    check(f"{name}: minimale Debian en LXC", "apt install curl" in text and "nesting" in text and "keyctl" in text)

# README-volgorde
order = ["A modding workbench for Forza Horizon 6", "https://docs.jbogaert.be/modlab/", "> [!WARNING]", "install.sh | bash",
         "install.ps1 | iex", "## Requirements", "## About this project", "## License"]
pos = [readme.find(s) for s in order]
check("README: volgorde", all(p >= 0 for p in pos) and pos == sorted(pos), pos)
check("README: AI-vermelding", "developed with the help of AI (Claude)" in readme)
check("README: SMB-stappen", "Advanced Sharing" in readme and "\\\\GAME-PC\\Mods" in readme)
for name, text in [("README", readme), ("README.nl", (ROOT / "README.nl.md").read_text())]:
    check(f"{name}: vereisten (gemeten waarden)", all(s in text for s in ("| 512 MB", "| 2 GB", "| 5 GB | 20 GB", "Compose v2", "WSL 2")))
check("README.nl: zelfde opbouw", [l for l in readme.splitlines() if l.startswith("## ")].__len__() == [l for l in (ROOT / "README.nl.md").read_text().splitlines() if l.startswith("## ")].__len__())
# .env.example (link in de README): alleen namen die compose.yaml kent, geen ingevulde geheimen
example = (ROOT / ".env.example").read_text()
ex = dict(l.split("=", 1) for l in example.splitlines() if l and not l.startswith("#"))
check(".env.example: namen uit compose.yaml", all("${%s:-" % k in compose for k in ex), sorted(ex))
check(".env.example: geheimen leeg", all(ex[k] == "" for k in ("MODLAB_SECRET_KEY", "MODLAB_AI_WORKER_TOKEN", "FREESOUND_API_KEY")))
for name, text in [("README", readme), ("README.nl", (ROOT / "README.nl.md").read_text())]:
    dead = [t for t in re.findall(r"\]\(([^)#:]+)\)", text) if not (ROOT / t).exists()]
    check(f"{name}: links naar bestanden in de repo bestaan", not dead, dead)
check("install.ps1: MODLAB_HTTPS=1 zet MODLAB_COOKIE_SECURE=1", "MODLAB_COOKIE_SECURE=$(if ($env:MODLAB_HTTPS -eq '1') { '1' })" in ps)
check("LICENSE: AGPL-3.0", "GNU AFFERO GENERAL PUBLIC LICENSE" in (ROOT / "LICENSE").read_text())
check("screenshots uit de README bestaan", all((ROOT / p).is_file() for p in re.findall(r"docs/assets/[\w/.-]+\.(?:png|svg)", readme)) and "home.png" in readme)
win_nl = (ROOT / "docs/windows.nl.md").read_text()
check("docs NL: SMB-stappen", "Geavanceerd delen" in win_nl and "\\\\GAME-PC\\Mods" in win_nl)
check("docs: Experimental + back-uptip", "make a backup of your mods and saves first" in docs_en and "maak eerst een back-up van je mods en saves" in docs_nl)

# compose.yaml: prebuilt image + bouwen uit broncode
check("compose: image + build", "image: ghcr.io/jbogaert-labs/modlab:" in compose and "build:" in compose)
check("compose: host.docker.internal", "host.docker.internal:host-gateway" in compose)

# PowerShell: geen exit (iex zou het venster sluiten), winget-id, RandomNumberGenerator
check("install.ps1: geen exit", re.search(r"(?m)^\s*exit\b", ps) is None)
check("install.ps1: winget Docker.DockerDesktop", "winget install -e --id Docker.DockerDesktop" in ps)
check("install.ps1: RandomNumberGenerator", "RandomNumberGenerator" in ps)
check("install.sh: set -euo pipefail", "set -euo pipefail" in sh)
check("install.sh: vraag via /dev/tty", "</dev/tty" in sh and "NONINTERACTIVE" in sh)

# publicatie naar jbogaert-labs/modlab: wat publish-to-public.yml eist
check("CHANGELOG met versiesectie + LICENSE", re.search(r"(?m)^## \[\d+\.\d+\.\d+\]", (ROOT / "CHANGELOG.md").read_text())
      is not None and (ROOT / "LICENSE").is_file())
# alleen in de dev-repo: de publicatie-workflows en scanregels gaan niet mee naar de publieke export
if (ROOT / ".github/workflows/publiceer.yml").is_file():
    pub = (ROOT / ".github/workflows/publiceer.yml").read_text()
    rel = (ROOT / ".github/public-workflows/release.yml").read_text()
    check("publiceer.yml: gedeelde workflow + dry_run standaard aan", "publish-to-public.yml@main" in pub
          and "public_repo: jbogaert-labs/modlab" in pub and "default: true" in pub)
    check("release.yml: release published, amd64+arm64, docs", "types: [published]" in rel
          and "linux/amd64,linux/arm64" in rel and "docs: true" in rel)
    check("geen andere workflows (geen test-CI)",
          sorted(p.name for p in (ROOT / ".github/workflows").iterdir()) == ["publiceer.yml"])
else:
    print("OVERGESLAGEN publicatie-workflows (publieke export)")

# ronde 14/12: Over & updates, Experimental-labels
idx = (ROOT / "ui/index.html").read_text()
check("Over & updates: sponsor + koffie (NL+EN)", "https://github.com/sponsors/Jonasz1996" in idx
      and "https://buymeacoffee.com/jbogaertlabs" in idx and "Over & updates" in idx and "About & updates" in idx
      and "koffie als je updates, nieuwe features en projecten wil blijven ontvangen" in idx
      and "keep receiving updates, new features and projects" in idx)
i18 = (ROOT / "ui/i18n.js").read_text()
check("Experimental-lijst + banner", "I.EXPERIMENTAL" in i18 and "markExperimental()" in i18 and "Experimenteel" in i18)

if shutil.which("shellcheck"):
    r = subprocess.run(["shellcheck", "-S", "warning", str(ROOT / "docs/install.sh")], capture_output=True, text=True)
    check("shellcheck -S warning", r.returncode == 0, r.stdout[-500:])
else:
    print("OVERGESLAGEN shellcheck (niet geïnstalleerd)")

pwsh = shutil.which("pwsh")
if pwsh:
    r = subprocess.run([pwsh, "-NoProfile", "-Command",
                        "$e=$null;[void][System.Management.Automation.Language.Parser]::ParseFile("
                        f"'{ROOT / 'docs/install.ps1'}',[ref]$null,[ref]$e);if($e){{$e;exit 1}}"],
                       capture_output=True, text=True)
    check("install.ps1 parset", r.returncode == 0, r.stdout[-500:])
else:
    print("OVERGESLAGEN pwsh-parse (pwsh niet geïnstalleerd)")

# install.sh echt draaien met nep-docker (alleen als root: chown 10001 / sudo)
if os.geteuid() == 0 and sys.platform.startswith("linux"):
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        fake = td / "bin"
        fake.mkdir()
        (fake / "docker").write_text("#!/bin/sh\necho \"docker $*\" >> \"$FAKE_LOG\"\n"
                                     "case \"$1 $2\" in \"compose version\") echo 'Docker Compose version v2.30.0';; esac\n"
                                     "if [ \"$1 $2\" = \"compose pull\" ] && [ -n \"$FAKE_PULL_FAILS\" ]; then exit 18; fi\n"
                                     "if [ \"$1 $2\" = \"compose up\" ]; then mkdir -p data/auth; "
                                     "[ -f data/auth/state.json ] || echo ab-cd-ef > data/auth/setup-code.txt; fi\n"
                                     "exit 0\n")
        (fake / "docker").chmod(0o755)
        # a web server that stands in for ModLab, on a free port
        web = HTTPServer(("127.0.0.1", 0), FakeModLab)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        env = dict(os.environ, PATH=f"{fake}:{os.environ['PATH']}", MODLAB_DIR=str(td / "modlab"),
                   MODLAB_COMPOSE_URL=(ROOT / "compose.yaml").as_uri(), FAKE_LOG=str(td / "log"), NONINTERACTIVE="1",
                   FAKE_PULL_FAILS="", MODLAB_WAIT="5", MODLAB_PORT=str(web.server_port), TZ="America/New_York")
        r1 = subprocess.run(["bash", str(ROOT / "docs/install.sh")], env=env, capture_output=True, text=True,
                            stdin=subprocess.DEVNULL)
        check("install.sh run 1", r1.returncode == 0, r1.stderr[-800:])
        check("install.sh toont instelcode en authenticator-app", "Setup code: ab-cd-ef" in r1.stdout
              and "authenticator app" in r1.stdout, r1.stdout[-800:])
        check("install.sh toont het adres", f":{web.server_port}/" in r1.stdout, r1.stdout[-800:])
        FakeModLab.status = 400
        r4 = subprocess.run(["bash", str(ROOT / "docs/install.sh")], env=env, capture_output=True, text=True,
                            stdin=subprocess.DEVNULL)
        check("antwoord 4xx (MODLAB_ALLOWED_HOSTS) telt als gezond", r4.returncode == 0, r4.stderr[-800:])
        FakeModLab.status = 502
        r5 = subprocess.run(["bash", str(ROOT / "docs/install.sh")], env=dict(env, MODLAB_WAIT="2"),
                            capture_output=True, text=True, stdin=subprocess.DEVNULL)
        check("app niet gezond: geen adres, wel uitleg", r5.returncode == 1 and "Open:" not in r5.stdout
              and "compose logs" in r5.stderr, r5.stdout[-400:] + r5.stderr[-400:])
        FakeModLab.status = 200
        envf = td / "modlab/.env"
        if envf.exists():
            first = envf.read_text()
            check(".env chmod 600", stat.S_IMODE(envf.stat().st_mode) == 0o600, oct(envf.stat().st_mode))
            key = re.search(r"^MODLAB_SECRET_KEY=(.+)$", first, re.M)
            try:
                from cryptography.fernet import Fernet
                Fernet(key.group(1).encode())
                check(".env: geldige Fernet-sleutel", True)
            except ImportError:
                print("OVERGESLAGEN Fernet-check (cryptography ontbreekt)")
            except Exception as e:  # noqa: BLE001
                check(".env: geldige Fernet-sleutel", False, e)
            check(".env: cookie-instelling leeg zonder MODLAB_HTTPS", "\nMODLAB_COOKIE_SECURE=\n" in first, first)
            r6 = subprocess.run(["bash", str(ROOT / "docs/install.sh")], env=dict(env, MODLAB_HTTPS="1", MODLAB_DIR=str(td / "https")),
                                capture_output=True, text=True, stdin=subprocess.DEVNULL)
            check(".env: MODLAB_HTTPS=1 zet MODLAB_COOKIE_SECURE=1", r6.returncode == 0
                  and "\nMODLAB_COOKIE_SECURE=1\n" in (td / "https/.env").read_text(), r6.stderr[-400:])
            check(".env: tijdzone van de machine", "\nTZ=America/New_York\n" in first, first)
            # account bestaat al: geen instelcode meer in de uitvoer
            (td / "modlab/data/auth/setup-code.txt").unlink()
            (td / "modlab/data/auth/state.json").write_text('{\n "users": {\n  "jan": {}\n },\n "sessions": {}\n}')
            r2 = subprocess.run(["bash", str(ROOT / "docs/install.sh")], env=env, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL)
            check("install.sh run 2 (update)", r2.returncode == 0, r2.stderr[-800:])
            check("update: geen instelcode als er een account is", "etup code" not in r2.stdout, r2.stdout[-800:])
            r3 = subprocess.run(["bash", str(ROOT / "docs/install.sh")], env=dict(env, FAKE_PULL_FAILS="1"),
                                capture_output=True, text=True, stdin=subprocess.DEVNULL)
            check("image ophalen mislukt: duidelijke melding", r3.returncode == 1 and "ghcr.io" in r3.stderr, r3.stderr[-800:])
            check(".env niet overschreven", envf.read_text() == first)
        else:
            check(".env aangemaakt", False)
        log = (td / "log").read_text() if (td / "log").exists() else ""
        check("compose pull + up -d", "docker compose pull" in log and "docker compose up -d" in log, log)
        placed = (td / "modlab/compose.yaml").read_text()
        check("compose.yaml geplaatst zonder build", placed == re.sub(r"(?m)^    build:\n(?:     .*\n)+", "", compose)
              and "build:" not in placed and "    restart: unless-stopped" in placed, placed[:900])
else:
    print("OVERGESLAGEN install.sh-run (niet als root)")

print()
if FAILS:
    print(f"{len(FAILS)} FOUT: {FAILS}")
    sys.exit(1)
print("alle installer-tests geslaagd")
