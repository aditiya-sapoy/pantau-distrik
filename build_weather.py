#!/usr/bin/env python3
"""Tambah field `w` (kode adm4 BMKG) ke tiap kamera berdasarkan reverse-geocode OSM.

Hasil di-cache di geocode.json supaya bisa dijalankan ulang tanpa kena rate-limit Nominatim.
"""
import gzip, json, os, re, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
WILAYAH_GZ = "/tmp/w.json.gz"
WILAYAH_URL = "https://raw.githubusercontent.com/EzkielynaGroup/mcp-wilayah-indonesia/main/data/wilayah.json.gz"
CACHE = os.path.join(HERE, "geocode.json")


def load_wilayah():
    if not os.path.exists(WILAYAH_GZ):
        urllib.request.urlretrieve(WILAYAH_URL, WILAYAH_GZ)
    rows = json.loads(gzip.open(WILAYAH_GZ, "rt").read())["wilayah"]
    by_code = {c: n for c, n in rows}
    return rows, by_code


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def strip_prefix(nama):
    n = re.sub(r"^(Kabupaten|Kab\.?|Kota Administrasi|Kota|Provinsi)\s+", "", nama, flags=re.I)
    return norm(n)


def reverse(la, lo):
    u = (f"https://nominatim.openstreetmap.org/reverse?lat={la}&lon={lo}"
         "&zoom=14&addressdetails=1&format=json&accept-language=id")
    req = urllib.request.Request(u, headers={"User-Agent": "pantau-distrik/1.0 (peta cctv tol)"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=25).read())
    except Exception as e:
        return {"error": type(e).__name__}


def geocode_all(pts):
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    todo = [p for p in pts if f"{p['la']},{p['lo']}" not in cache]
    print(f"geocode: {len(pts)} titik, {len(todo)} belum ada di cache")
    for i, p in enumerate(todo, 1):
        k = f"{p['la']},{p['lo']}"
        cache[k] = reverse(p["la"], p["lo"])
        if i % 25 == 0:
            json.dump(cache, open(CACHE, "w"))
            print(f"  {i}/{len(todo)}")
        time.sleep(1.1)
    json.dump(cache, open(CACHE, "w"))
    return cache


def resolve(addr, rows):
    """addr (dict alamat OSM) -> kode adm4"""
    prov = strip_prefix(addr.get("state") or "")
    if not prov and "jakarta" in norm(addr.get("city") or ""):
        prov = "jakarta"
    prov_code = next((c for c, n in rows if c.count(".") == 0 and strip_prefix(n) == prov), None)

    kab = addr.get("county") or addr.get("city") or ""
    if "jakarta" in norm(kab) or not kab or kab == "Daerah Khusus Ibukota Jakarta":
        kab = "Jakarta Selatan"  # default fallback jakarta
    kab_is_city = bool(addr.get("city")) and not addr.get("county")
    kec = addr.get("city_district") or addr.get("suburb") or ""
    desa = addr.get("village") or addr.get("suburb") or ""

    kab_n = strip_prefix(kab)
    kab_code = None
    for flip in (True, False):  # coba Kota dulu, lalu Kabupaten
        for code, nama in rows:
            if code.count(".") != 1:
                continue
            base = strip_prefix(nama)
            if base == kab_n or kab_n in base or base in kab_n:
                is_kota = nama.lower().startswith("kota")
                if is_kota == flip:
                    kab_code = code
                    break
        if kab_code:
            break
    if not kab_code and prov_code:
        if desa:
            for code, nama in rows:
                if code.count(".") == 3 and code.startswith(prov_code + ".") and norm(nama) == norm(desa):
                    return code, "provinsi-level"
        return None, f"kabupaten '{kab}' tidak ketemu (prov {prov})"
    if not kab_code:
        return None, f"kabupaten '{kab}' tidak ketemu (prov {prov})"

    kec_n = norm(kec)
    kec_code = None
    if kec_n:
        for code, nama in rows:
            if code.count(".") == 2 and code.startswith(kab_code + ".") and norm(nama) == kec_n:
                kec_code = code
                break

    desa_n = norm(desa)
    if kec_code and desa_n:
        for code, nama in rows:
            if code.count(".") == 3 and code.startswith(kec_code + ".") and norm(nama) == desa_n:
                return code, None
    if desa_n:  # cari desa bernama sama di kabupaten itu
        for code, nama in rows:
            if code.count(".") == 3 and code.startswith(kab_code + ".") and norm(nama) == desa_n:
                return code, None
    if kec_code:
        for code, nama in rows:
            if code.count(".") == 3 and code.startswith(kec_code + "."):
                return code, "kecamatan-level"
    for code, nama in rows:
        if code.count(".") == 3 and code.startswith(kab_code + "."):
            return code, "kabupaten-level"
    return None, "tidak ada desa"


def main():
    rows, _ = load_wilayah()
    files = ["cams.json", "bandung.json"]
    data = {f: json.load(open(os.path.join(HERE, f))) for f in files}
    pts = [c for f in files for c in data[f]]

    cache = geocode_all(pts)
    stats = {"ok": 0, "kec": 0, "kab": 0, "fail": 0}
    for f in files:
        for c in data[f]:
            g = cache.get(f"{c['la']},{c['lo']}") or {}
            addr = g.get("address") or {}
            code, why = resolve(addr, rows)
            if code:
                c["w"] = code
                if why == "kecamatan-level":
                    stats["kec"] += 1
                elif why == "kabupaten-level":
                    stats["kab"] += 1
                else:
                    stats["ok"] += 1
            else:
                stats["fail"] += 1
                c.pop("w", None)
                print(f"  GAGAL {c['n'][:40]:42} {why}")
        json.dump(data[f], open(os.path.join(HERE, f), "w"), ensure_ascii=False, separators=(",", ":"))
    print("hasil:", stats, "| kode unik:", len({c['w'] for f in files for c in data[f] if c.get('w')}))


if __name__ == "__main__":
    main()
