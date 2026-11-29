#!/usr/bin/env python3
"""MCDL (mc.minebbs.com) full pagination crawl + redirect resolution probe."""
import json, time, collections, pathlib, threading
from concurrent.futures import ThreadPoolExecutor
import requests

BASE = "https://api.mc.minebbs.com/api/v1/versions/"
OUT = pathlib.Path("/data/minecraft-sources/cache/mcdl_probe")
OUT.mkdir(parents=True, exist_ok=True)
S = requests.Session()
S.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Referer": "https://mc.minebbs.com/",
    "Origin": "https://mc.minebbs.com",
    "Accept": "application/json",
})


def fetch(page, tries=5):
    for a in range(tries):
        try:
            r = S.get(BASE, params={"page": page, "pageSize": 10}, timeout=45)
            if "json" in r.headers.get("content-type", ""):
                return r.json()
        except Exception:
            pass
        time.sleep(3 * (a + 1))
    raise RuntimeError(f"page {page} failed")


t0 = time.time()
first = fetch(1)
total_pages = int(first.get("totalPages") or 1)
pages = {1: first}
print(f"[{time.time()-t0:5.1f}s] totalPages={total_pages}", flush=True)
for n in range(2, total_pages + 1):
    time.sleep(0.35)
    pages[n] = fetch(n)
    if n % 10 == 0:
        print(f"[{time.time()-t0:5.1f}s] page {n}/{total_pages}", flush=True)
(OUT / "pages.json").write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")

items = []
for n in range(1, total_pages + 1):
    items.extend(pages[n].get("data") or [])
print(f"pages={total_pages} items={len(items)}", flush=True)

plat = collections.Counter(i.get("platform") for i in items)
env = collections.Counter(i.get("environment") for i in items)
nlinks = collections.Counter(len(i.get("downloadlinks") or []) for i in items)
ids = [i.get("id") for i in items]
print("platform:", dict(sorted(plat.items(), key=lambda x: str(x[0]))))
print("environment:", dict(sorted(env.items(), key=lambda x: str(x[0]))))
print("downloadlinks-count distribution:", dict(sorted(nlinks.items())))
print("unique ids:", len(set(ids)), "dup ids:", len(ids) - len(set(ids)))

links = []
for i in items:
    for l in i.get("downloadlinks") or []:
        if l and l not in links:
            links.append(l)
print(f"unique downloadlinks: {len(links)}", flush=True)

lock = threading.Lock()
res = {}


def resolve(link):
    url = "https:" + link if link.startswith("//") else link
    for a in range(3):
        try:
            r = S.head(url, allow_redirects=False, timeout=25)
            loc = r.headers.get("Location", "")
            if loc:
                with lock:
                    res[link] = (r.status_code, loc)
                return
            if r.status_code == 429:
                time.sleep(2 * (a + 1))
                continue
            with lock:
                res[link] = (r.status_code, "")
            return
        except Exception as e:
            time.sleep(1.2 * (a + 1))
            err = f"{type(e).__name__}: {e}"
    with lock:
        res[link] = (0, "ERR " + err[:80])


with ThreadPoolExecutor(max_workers=3) as ex:
    list(ex.map(resolve, links))
print(f"[{time.time()-t0:5.1f}s] resolved {len(res)} links", flush=True)

hosts = collections.Counter()
status = collections.Counter()
samples = {}
for l, (code, loc) in res.items():
    status[code] += 1
    if loc:
        h = loc.split("/")[2] if "//" in loc else loc[:40]
        hosts[h] += 1
        samples.setdefault(h, loc)
print("redirect status:", dict(status))
print("top destination hosts:")
for h, c in hosts.most_common(20):
    print(f"  {c:4d}  {h}   e.g. {samples[h][:110]}")

per_item_channels = collections.Counter()
for i in items:
    per_item_channels[tuple(sorted({(res.get(l, (0,''))[1].split('/')[2] if res.get(l,(0,''))[1] and '//' in res.get(l,(0,''))[1] else 'DEAD') for l in (i.get('downloadlinks') or [])}))] += 1
print("\ndistinct channel-sets per version (top 10):")
for k, c in per_item_channels.most_common(10):
    print(f"  {c:4d}  {k}")

(OUT / "summary.json").write_text(json.dumps({
    "total_pages": total_pages, "items": len(items),
    "platform": {str(k): v for k, v in plat.items()},
    "environment": {str(k): v for k, v in env.items()},
    "links": {l: {"status": c, "loc": d} for l, (c, d) in res.items()},
    "hosts": dict(hosts),
}, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"[{time.time()-t0:5.1f}s] done -> {OUT}", flush=True)
