"""Every prebuilt binary in vendor/ (ReShade add-ons, GTA audio DLL) is listed in vendor/SHA256SUMS with the
checksum of the CI build it came from; a binary that changes without updating the list fails here."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "vendor"


def main():
    listed = {}
    for line in (VENDOR / "SHA256SUMS").read_text().splitlines():
        if line.strip():
            digest, name = line.split(None, 1)
            listed[name.strip().lstrip("*")] = digest
    binaries = sorted(p.relative_to(VENDOR).as_posix() for p in VENDOR.rglob("*")
                      if p.is_file() and p.suffix.lower() in (".dll", ".addon64", ".exe", ".asi", ".so"))
    assert binaries, "no binaries found in vendor/"
    missing = [b for b in binaries if b not in listed]
    assert not missing, f"not in vendor/SHA256SUMS: {missing}"
    for name, digest in listed.items():
        f = VENDOR / name
        assert f.is_file(), f"listed but missing: {name}"
        got = hashlib.sha256(f.read_bytes()).hexdigest()
        assert got == digest, f"{name}: sha256 {got} does not match vendor/SHA256SUMS"
    print(f"OK   {len(listed)} vendored binaries match vendor/SHA256SUMS")
    print("ALL OK")


if __name__ == "__main__":
    main()
