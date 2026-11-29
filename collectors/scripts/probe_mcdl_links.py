#!/usr/bin/env python3
"""Resolve every MCDL redirect with GET (no follow) — HEAD is unreliable here."""
import json, time, collections, pathlib, threading
from concurrent.futures import ThreadPoolExecutor
import requests

P = pathlib.Path("/data/minecraft-sources/cache/mcdl_probe")
pages = json.loads((P / "pages.json").read_text(encoding="utf-8"))
items = [i for p in pages.values() for i in (p.get("data") or [])]
S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
                  "Referer": "https://mc.minebbs.com/"})
lock = threading.Lock()
res = {}
links = []
for it in items:
    for l in it.get("downloadlinks") or []:
        if l not in res and l not in links:
            links.append(l)


def one(link):
    url = "https:" + link if link.startswith("//") else link
    for a in range(4):
        try:
            r = S.get(url, allow_redirects=False, timeout=30)
            loc = r.headers.get("Location", "")
            if r.status_code in (301, 302, 303, 307, 308):
                with lock:
                    res[link] = (r.status_code, loc)
                return
            if r.status_code == 429:
                time.sleep(3 * (a + 1))
                continue
            with lock:
                res[link] = (r.status_code, loc or "")
            return
        except Exception as e:
            time.sleep(1.5 * (a + 1))
            err = f"{type(e).__name__}"
    with lock:
        res[link] = (0, "ERR:" + err)


t0 = time.time()
with ThreadPoolExecutor(max_workers=4) as ex:
    list(ex.map(one, links))
print(f"resolved {len(res)}/{len(links)} in {time.time()-t0:.0f}s", flush=True)

host = collections.Counter()
dead = 0
for l, (code, loc) in res.items():
    if not loc or "mc.minebbs.com" in loc:
        dead += 1
        host["(dead->home)"] += 1
    else:
        host[loc.split("/")[2]] += 1
alive = len(res) - dead
print(f"alive={alive} dead={dead} ({dead/len(res)*100:.1f}%)")
for h, c in host.most_common(15):
    print(f"  {c:5d} {h}")

per = collections.Counter()
for it in items:
    st = []
    for l in it.get("downloadlinks") or []:
        c, loc = res.get(l, (0, ""))
        st.append(loc.split("/")[2] if loc and "mc.minebbs.com" not in loc else "DEAD")
    per[tuple(st)] += 1
print("\nchannel sets (top 12):")
for k, c in per.most_common(12):
    print(f"  {c:4d} {' + '.join(k)}")

(P / "links_get.json").write_text(json.dumps({"res": res, "alive": alive, "dead": dead, "hosts": dict(host)},
                                             ensure_ascii=False), encoding="utf-8")
print("saved", P / "links_get.json")
