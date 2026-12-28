#!/usr/bin/env python3
"""Ambil daftar CCTV tol dari BPJT -> cams.json (semua yang online; koordinat rusak/kosong diisi perkiraan)."""
import json, re, statistics, urllib.request
from urllib.parse import quote

URL = "https://bpjt.pu.go.id/cctv/"
REQ = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
html = urllib.request.urlopen(REQ, timeout=60).read().decode("utf-8", "ignore")

m = re.search(r'(\{"[a-z0-9_-]+":\[\{"id":"\d+".*?\}\]\})', html, re.S)
assert m, "blob JSON tidak ketemu di halaman BPJT"
groups = json.loads(m.group(1))

# ruas yang sama sekali belum punya kamera berkoordinat -> titik tengah ruas (Nominatim)
RUAS_FALLBACK = {
    "Kuala Tanjung - Tebing Tinggi - Parapat": (3.32789, 99.37487),
    "Soroja Integrasi": (-7.005754, 107.533361),
}
KM = re.compile(r"KM\.?\s*(\d{1,3})(?:\s*\+\s*(\d{1,3}))?|(\d{1,3})\s*\+\s*(\d{1,3})")


def coord(s, lat=False):
    if s is None:
        return None
    s = str(s).strip().replace(" ", "")
    if not s:
        return None
    hemi = s[-1] if s[-1] in "NSEW" else ""
    if hemi:
        s = s[:-1]
    neg = s.startswith("-")
    s = s.lstrip("+-")
    s = s.strip(".,")
    if not s:
        return None
    if s.count(",") > 1:  # fixed-point 1e7 dengan pemisah ribuan
        v = int(s.replace(",", "")) / 1e7
    else:
        try:
            v = float(s.replace(",", "."))
        except ValueError:
            return None
        if abs(v) > 180:  # fixed-point 1e7 tanpa pemisah
            v /= 1e7
        if lat and abs(v) > 90:  # lat yang tersimpan 10x terlalu besar
            v /= 10
    if neg:
        v = -v
    if hemi in ("S", "W"):
        v = -abs(v)
    return v


def in_range(la, lo):
    return -11.5 <= la <= 7 and 94 <= lo <= 142


def embed(c, name):
    st = (c.get("stream") or "").strip()
    hls = (c.get("streamhls") or "").strip()
    if c.get("protocol") == "embedded" and "play.html" in hls:
        return hls
    for u in (st, hls):
        if u.endswith(".m3u8"):
            return "player.html?u=" + quote(u, safe="") + "&n=" + quote(name, safe="")
    if st.startswith("https://jid.jasamarga.com/cctv2"):  # halaman JID tak bisa di-iframe
        return "player.html?u="
    return st


def km_of(name):
    mm = KM.search(name)
    if not mm:
        return None
    if mm.group(1) is not None:
        return int(mm.group(1)) + (int(mm.group(2)) / 1000 if mm.group(2) else 0)
    return int(mm.group(3)) + int(mm.group(4)) / 1000


PREFIX = re.compile(r"([A-Za-z]+)\s+KM\.?\s*\d", re.I)


def km_prefix(name):
    mm = PREFIX.search(name)
    return mm.group(1).upper() if mm else ""


cams = []
for group in groups.values():
    for c in group:
        if c.get("status") not in ("online", "1"):  # "1" = online (kamera Jasa Marga)
            continue
        la, lo = coord(c.get("lat"), True), coord(c.get("lon"))
        if lo is not None and -142 < lo < -94:  # minus nyasar di longitude
            lo = -lo
        if la is not None and lo is not None and not in_range(la, lo) and in_range(lo, la):
            la, lo = lo, la  # kolom lat/lon ketukar
        if la is None or lo is None or not in_range(la, lo):
            continue  # koordinat kosong/rusak: lebih baik tak tampil daripada pinpoint ngawur
        name = (c.get("nama_segment") or "").strip() or "CCTV"
        cams.append({
            "i": c["id"], "r": c.get("nama_ruas", ""), "n": name,
            "la": round(la, 6), "lo": round(lo, 6),
            "e": embed(c, name), "p": c.get("protocol", ""),
        })

by_ruas = {}
for c in cams:
    by_ruas.setdefault(c["r"], []).append(c)

fixed = filled = 0
for r, g in by_ruas.items():
    valid = [c for c in g if c["la"] is not None]
    if not valid:
        if r in RUAS_FALLBACK:
            for c in g:
                c["la"], c["lo"] = RUAS_FALLBACK[r]
                c["a"] = 1
                filled += 1
        continue
    # Koordinat yang jelas salah (jauh dari kamera lain di ruas yang sama) -> pakai median ruas
    if len(valid) >= 3:
        mla = statistics.median(o["la"] for o in valid)
        mlo = statistics.median(o["lo"] for o in valid)
        for c in valid:
            if ((c["la"] - mla) ** 2 + (c["lo"] - mlo) ** 2) ** 0.5 > 1.5:
                c["la"], c["lo"] = mla, mlo
                fixed += 1
    # Isi kamera tanpa koordinat: interpolasi km antar kamera ruas, kalau tidak ada -> median ruas
    mla = statistics.median(o["la"] for o in valid)
    mlo = statistics.median(o["lo"] for o in valid)
    known = sorted(((km_of(c["n"]), km_prefix(c["n"]), c) for c in valid if km_of(c["n"]) is not None), key=lambda t: t[0])
    for c in g:
        if c["la"] is not None:
            continue
        k = km_of(c["n"])
        pos = None
        pool = [x for x in known if x[1] == km_prefix(c["n"])] or known
        if k is not None and pool:
            before = [x for x in pool if x[0] <= k]
            after = [x for x in pool if x[0] >= k]
            if before and after and before[-1][0] != after[0][0]:
                (k1, _, a), (k2, _, b) = before[-1], after[0]
                t = (k - k1) / (k2 - k1)
                pos = (a["la"] + t * (b["la"] - a["la"]), a["lo"] + t * (b["lo"] - a["lo"]))
            else:
                near = min(pool, key=lambda x: abs(x[0] - k))[2]
                pos = (near["la"], near["lo"])
        c["la"], c["lo"] = pos if pos else (mla, mlo)
        c["la"], c["lo"] = round(c["la"], 6), round(c["lo"], 6)
        c["a"] = 1
        filled += 1

json.dump(cams, open("cams.json", "w"), ensure_ascii=False, separators=(",", ":"))
print(len(cams), "kamera online;", fixed, "koordinat salah diperbaiki;", filled, "tanpa koordinat diisi perkiraan")
