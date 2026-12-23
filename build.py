#!/usr/bin/env python3
"""Builds one compact file of every UK forecourt and its latest prices from the government Fuel Finder API.
Credentials come from env FF_CLIENT_ID / FF_CLIENT_SECRET (or ~/.fuelfinder/ locally); they're never printed.
Output: out/prices.json  {"updated": ISO time, "stations": [...]}
Each station: {"i": id (first 16 chars), "n": trading name, "b": brand, "a": address, "p": postcode,
               "y": lat, "x": lng, "m": motorway?, "s": supermarket?, "f": {"E10": [pence, "ISO price time"], ...}}
"""
import json, os, time, urllib.request, urllib.error, datetime

BASE = "https://www.fuel-finder.service.gov.uk"
UA = "GCDevelopment-FuelPrices/1.0 (+https://gavla.github.io/gc-dev/)"

def secret(name, file):
    v = os.environ.get(name)
    return (v if v else open(os.path.expanduser(f"~/.fuelfinder/{file}")).read()).strip()

def token():
    body = json.dumps({"client_id": secret("FF_CLIENT_ID", "client_id"), "client_secret": secret("FF_CLIENT_SECRET", "client_secret")}).encode()
    req = urllib.request.Request(BASE + "/api/v1/oauth/generate_access_token", data=body, headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": UA})
    r = json.load(urllib.request.urlopen(req, timeout=30))
    return r.get("data", r)["access_token"]

def batches(path, tok):
    out, n = [], 1
    while True:
        req = urllib.request.Request(f"{BASE}{path}?batch-number={n}", headers={"Authorization": "Bearer " + tok, "Accept": "application/json", "User-Agent": UA})
        for attempt in range(4):
            try:
                raw = urllib.request.urlopen(req, timeout=60).read(); break
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 3: time.sleep(5 * (attempt + 1)); continue
                if e.code == 404: raw = b"[]"; break
                raise
        j = json.loads(raw)
        items = j if isinstance(j, list) else j.get("data", [])
        out += items
        if len(items) < 500: return out
        n += 1
        time.sleep(0.8)   # one request at a time, well under 100 a minute

def fuel_code(t):
    return {"E10": "E10", "E5": "E5", "B7_STANDARD": "B7", "B7_PREMIUM": "SDV", "B10": "B10", "HVO": "HVO"}.get(t, t)

def main():
    tok = token()
    stations = batches("/api/v1/pfs", tok)
    prices = {p["node_id"]: p.get("fuel_prices") or [] for p in batches("/api/v1/pfs/fuel-prices", tok)}
    out = []
    for s in stations:
        if s.get("permanent_closure"): continue
        loc = s.get("location") or {}
        if loc.get("latitude") is None: continue
        f = {}
        for fp in prices.get(s["node_id"], []):
            if fp.get("price"): f[fuel_code(fp["fuel_type"])] = [fp["price"], (fp.get("price_last_updated") or "")[:19]]
        if not f: continue
        addr = ", ".join(x for x in [loc.get("address_line_1"), loc.get("address_line_2"), loc.get("city")] if x)
        out.append({"i": s["node_id"][:16], "n": (s.get("trading_name") or "").title(), "b": s.get("brand_name") or "",
                    "a": addr.title(), "p": loc.get("postcode") or "", "y": round(loc["latitude"], 5), "x": round(loc["longitude"], 5),
                    "m": 1 if s.get("is_motorway_service_station") else 0, "s": 1 if s.get("is_supermarket_service_station") else 0,
                    "t": 1 if s.get("temporary_closure") else 0, "f": f})
    os.makedirs("out", exist_ok=True)
    doc = {"updated": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"), "count": len(out), "stations": out}
    with open("out/prices.json", "w") as fh: json.dump(doc, fh, separators=(",", ":"))
    print(f"stations {len(stations)} with prices {len(out)} bytes {os.path.getsize('out/prices.json')}")

if __name__ == "__main__":
    main()
