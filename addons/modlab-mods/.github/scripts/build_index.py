"""Builds index.json and README.md from the releases of this repository (standard library only).

Every release with tag <id>-v<x.y.z> and a manifest.json asset is one version of a mod. index.json has one entry per
mod (newest version first in 'versions'); ModLab's Mod catalog reads it. The README shows a gallery with the first
screenshot of every mod.
"""
import json
import os
import re
import urllib.request

REPO = os.environ["REPO"]
TOKEN = os.environ.get("GH_TOKEN", "")
API = "https://api.github.com"
TAG = re.compile(r"([a-z0-9][a-z0-9-]{1,59})-v(\d{1,4}\.\d{1,4}\.\d{1,4})")
GAMES = {"gta-sa": "GTA San Andreas DE", "gta-vc": "GTA Vice City DE", "gta3": "GTA III DE", "fh6": "Forza Horizon 6"}


def get(url, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"Accept": accept, "Authorization": f"Bearer {TOKEN}",
                                               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "modlab-mods"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def releases():
    out, page = [], 1
    while True:
        batch = json.loads(get(f"{API}/repos/{REPO}/releases?per_page=100&page={page}"))
        out += batch
        if len(batch) < 100:
            return out
        page += 1


def esc(s):
    return str(s or "").replace("|", "\\|").replace("<", "&lt;").replace("\n", " ")


def main():
    mods = {}
    for rel in releases():
        if rel.get("draft") or rel.get("prerelease"):
            continue
        m = TAG.fullmatch(rel.get("tag_name") or "")
        assets = {a["name"]: a for a in rel.get("assets", [])}
        if not m or "manifest.json" not in assets:
            continue
        mid, ver = m.groups()
        try:
            man = json.loads(get(assets["manifest.json"]["url"], "application/octet-stream"))
        except Exception as e:  # noqa: BLE001
            print(f"skip {rel['tag_name']}: manifest unreadable ({e})")
            continue
        if man.get("id") != mid or man.get("version") != ver:
            print(f"skip {rel['tag_name']}: manifest id/version does not match the tag")
            continue
        bundle = man.get("bundle") or {}
        v = {"version": ver, "tag": rel["tag_name"], "published": rel.get("published_at"), "url": rel.get("html_url"),
             "manifest_url": assets["manifest.json"]["browser_download_url"],
             "bundle_url": (assets.get(bundle.get("name") or "") or {}).get("browser_download_url"),
             "bundle_sha256": bundle.get("sha256"), "bundle_size": bundle.get("size"),
             "screenshots": [a["browser_download_url"] for n, a in sorted(assets.items()) if n.startswith("screenshot-")],
             "name": man.get("name") or mid, "game": man.get("game"), "description": man.get("description") or "",
             "license": man.get("license") or "", "contains_game_assets": bool(man.get("contains_game_assets"))}
        mods.setdefault(mid, []).append(v)
    out = []
    for mid, vs in mods.items():
        vs.sort(key=lambda v: tuple(int(p) for p in v["version"].split(".")), reverse=True)
        out.append({"id": mid, **vs[0], "versions": [{k: v[k] for k in ("version", "tag", "published", "url",
                                                                         "manifest_url", "bundle_url")} for v in vs]})
    out.sort(key=lambda x: x["id"])
    with open("index.json", "w") as f:
        json.dump({"schema": 1, "repo": REPO, "mods": out}, f, indent=1)
        f.write("\n")

    lines = ["# ModLab mods", "",
             "Mods made with [ModLab](https://github.com/jbogaert-labs/modlab). Install them from ModLab's "
             "**Mod catalog** page (checks sha256 and backs up the original first), or download the zip from the "
             "release and follow its notes.", "",
             "Mods that contain modified files of a game need your own copy of that game.", ""]
    if not out:
        lines.append("_No mods published yet._")
    for m in out:
        shot = (m["screenshots"] or [None])[0]
        lines += [f"## {esc(m['name'])}", ""]
        if shot:
            lines += [f"[![{esc(m['name'])}]({shot})]({m['url']})", ""]
        lines += [esc(m["description"]), "",
                  f"**Game:** {GAMES.get(m['game'], esc(m['game']))} · **Version:** {m['version']} · "
                  f"[Release]({m['url']})" + (f" · [Download]({m['bundle_url']})" if m["bundle_url"] else ""), ""]
    with open("README.md", "w") as f:
        f.write("\n".join(lines).rstrip() + "\n")
    print(f"{len(out)} mod(s) in index.json")


if __name__ == "__main__":
    main()
