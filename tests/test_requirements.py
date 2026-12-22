"""The package lists: requirements.txt is complete, pinned and has checksums; the image installs it that way.

    python tests/test_requirements.py
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
fails = []


def check(name, ok, extra=""):
    print(("OK   " if ok else "FAIL ") + name + (f"  ({extra})" if not ok and extra else ""))
    if not ok:
        fails.append(name)


def entries(path):
    text = re.sub(r"\\\n", " ", (ROOT / path).read_text())
    return [x.strip() for x in text.splitlines() if x.strip() and not x.lstrip().startswith("#")]


def split(line):
    m = re.match(r"([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?\s*(==|>=)\s*([^\s;]+)", line)
    return m and (re.sub(r"[-_.]+", "-", m.group(1)).lower(), m.group(2), m.group(3))


key = lambda v: [int(x) for x in re.findall(r"\d+", v)]  # noqa: E731
lock = {}
for line in entries("requirements.txt"):
    s = split(line)
    check(f"requirements.txt: {line.split()[0]} pinned with checksums",
          bool(s) and s[1] == "==" and re.search(r"--hash=sha256:[0-9a-f]{64}", line) is not None)
    if s:
        lock[s[0]] = s[2]
for line in entries("requirements.in"):
    s = split(line)
    ok = bool(s) and s[0] in lock and (lock[s[0]] == s[2] if s[1] == "==" else key(lock[s[0]]) >= key(s[2]))
    check(f"requirements.in: {line} is in requirements.txt", ok, "run uv pip compile, see requirements.in")
check("the image installs with checksums", "pip install --require-hashes -r requirements.txt" in (ROOT / "Dockerfile").read_text())
used = [str(f.relative_to(ROOT)) for d in ("plugins", "app.py", "audiocore", "vendor/fh6synth")
        for f in ([ROOT / d] if (ROOT / d).is_file() else (ROOT / d).rglob("*.py")) if "ImageMath" in f.read_text(errors="replace")]
check("ImageMath is not used (see .github/workflows/pip-audit.yml)", not used, ", ".join(used))

print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED"))
sys.exit(1 if fails else 0)
