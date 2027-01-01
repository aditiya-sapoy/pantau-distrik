#!/usr/bin/env python3
"""Pindai URL stream di cams.json, tandai yang mati ('dead': 1). Tidak memfilter: sebagian endpoint
butuh Referer/cookie, dan 404 di sini bukan jaminan mati untuk perangkat pengguna."""
import json, sys, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit, unquote

def extract_url(c):
    e = c.get("e") or ""
    if e.startswith("player.html?u="):
        u = e[len("player.html?u="):]
        return "" if u.startswith("&") else unquote(u.split("&n=")[0])
    return e.split("&n=")[0] if e.startswith("http") else ""

def check(u, timeout=8):
    try:
        req = urllib.request.Request(u, headers={
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://pantau-distrik.pages.dev/",
        })
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200
    except urllib.error.HTTPError:
        return False
    except Exception:
        return False

PATH = sys.argv[1] if len(sys.argv) > 1 else "cams.json"
cams = json.load(open(PATH))
urls = {}
for c in cams:
    u = extract_url(c)
    if u:
        urls.setdefault(u, c["i"])

todo = list(urls)
if len(sys.argv) > 2:
    todo = todo[: int(sys.argv[2])]

alive = {}
with ThreadPoolExecutor(max_workers=48) as ex:
    for u, ok in zip(todo, ex.map(check, todo)):
        alive[u] = ok

print(f"cek {len(todo)} URL -> {sum(alive.values())} hidup")
changed = 0
for c in cams:
    u = extract_url(c)
    if u not in alive:  # tidak ikut dicek (dibatasi argv[2]) -> jangan diubah
        continue
    dead = bool(u) and not alive[u]
    if c.get("dead") and not dead:
        c.pop("dead", None); changed += 1
    elif dead and not c.get("dead"):
        c["dead"] = 1; changed += 1
json.dump(cams, open(PATH, "w"), ensure_ascii=False, separators=(",", ":"))
print(f"tag diubah: {changed} (total mati: {sum(1 for c in cams if c.get('dead'))})")