"""Download 4 freely licensed Wikimedia Commons photos per attraction and record their credits.

Usage: python scripts/fetch_images.py [--loop] [id ...]
Covers first: candidates come from a few batched API calls (Wikidata P18, lead image and all images of the zh/en/ja
Wikipedia articles), one photo is saved for every attraction, and only then photos 2-4, using one Commons search per
attraction that is still short. --loop repeats until every attraction has 4 photos or three passes add nothing.
Resumable: a slot is skipped when its jpg and its credit both exist. To replace a bad picture, add its
Commons title to scripts/image_rejects.json ({"<id>": ["File:..."]}); the next run deletes and refills it.
A title listed under "pins" ({"pins": {"<id>": ["File:..."]}}) is tried before any other candidate.
"""
import concurrent.futures
import html
import io
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import httpx
from PIL import Image, ImageStat

ROOT = Path(__file__).resolve().parent.parent
BATCH_DIR = Path(os.environ.get("BATCH_DIR", ROOT / "scripts" / "attractions"))
IMG_DIR = Path(os.environ.get("IMG_DIR", ROOT / "assets" / "images"))
CREDITS = Path(os.environ.get("CREDITS", ROOT / "data" / "image_credits.json"))
CACHE = ROOT / "scripts" / "raw_fetch_cache.json"  # file metadata already fetched; safe to delete
REJECTS = ROOT / "scripts" / "image_rejects.json"
HEADERS = {"User-Agent": "TaiwanMapBuilder/1.0 (offline dataset builder)"}
COMMONS = "https://commons.wikimedia.org/w/api.php"
ZHWIKI = "https://zh.wikipedia.org/w/api.php"
WIKIDATA = "https://www.wikidata.org/w/api.php"
TARGET, WORKERS = 4, 3

BAD_TITLE = re.compile(
    r"\b(maps?|logo|icon|flags?|coat of arms|diagram|floor ?plan|locator|emblem|seal|signs?|signage|signboard|plaque|"
    r"tickets?|stamps?|charts?|portrait|posters?|banner|screenshot|selfie|menu|brochure|leaflet|model|"
    r"president|minister|mayor|ambassador|delegation|press conference|ceremony|painting|postcard|"
    r"toilets?|restroom|parking|timetable|19[0-8]\d)\b|"
    r"地圖|路線圖|平面圖|標誌|告示|解說牌|指示牌|說明牌|車票|門票|郵票|總統|市長|縣長|副總統|記者會|合影|明信片|繪葉書|絵葉書|舊照|老照片|日治時期照|廁所|洗手間|停車場",
    re.I)

FOOD = re.compile(r"noodle|soup|\bfood|dish|meal|cuisine|snack|\bcat\b|\bdog\b|\bbus\b|insect|麵|小吃|料理|公車|客運|車站出口|cosplay|hanfu|model|wedding|外拍|婚紗|人像|寫真|exhibition|特展", re.I)

GENERIC = {"File:" + t + ".jpg" for t in (
    "Everest, Nuptse, Khumbu Glacier, Nepal, Himalayas", "Huka Falls", "Taipei 101 from afar", "Wapiti from Wagon Trails",
    "MercadodeSanJuandeDios", "World Game 2009 Stadium completed", "Double lions gold")} | {"File:Breeze Center.JPG"}

lock = threading.Lock()
pause_until, next_call = {}, {}  # per host
GAP = {"upload.wikimedia.org": 0.12}  # seconds between requests; API hosts use 0.7
clients = httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True)


def get(url, form=None):
    """GET, paced per host, with a shared back-off so that one 429 slows every worker."""
    host = httpx.URL(url).host
    for attempt in range(25):
        with lock:
            at = max(time.time(), next_call.get(host, 0), pause_until.get(host, 0))
            next_call[host] = at + GAP.get(host, 0.7)
        time.sleep(max(0, at - time.time()))
        try:
            r = clients.post(url, data=form) if form else clients.get(url)
        except httpx.HTTPError:
            time.sleep(1.5 * (attempt + 1))
            continue
        if r.status_code == 429 or r.status_code >= 500:
            ra = r.headers.get("retry-after", "")
            delay = int(ra) if ra.isdigit() else 3 * (attempt + 1)
            print(f"  {host} HTTP {r.status_code}, waiting {delay}s", flush=True)
            with lock:
                pause_until[host] = max(pause_until.get(host, 0), time.time() + delay)
            continue
        return r if r.status_code == 200 else None
    raise RuntimeError(f"gave up on {url}")


def api(url, **params):
    r = get(url, {"format": "json", "formatversion": 2, **params})
    data = r.json() if r else {}
    if "error" in data:
        print("  API error:", data["error"].get("info"), flush=True)
    return data


II = dict(prop="imageinfo|globalusage", gulimit=500, guprop="namespace", iiprop="url|size|mime|extmetadata", iiurlwidth=960,
          iiextmetadatafilter="LicenseShortName|LicenseUrl|Artist|DateTimeOriginal|Assessments|Credit|Attribution")


def file_infos(titles):
    out = []
    for i in range(0, len(titles), 50):
        d = api(COMMONS, action="query", titles="|".join(titles[i:i + 50]), redirects=1, **II)
        out += d.get("query", {}).get("pages", [])
    return out


def search(q, n=50):
    d = api(COMMONS, action="query", generator="search", gsrnamespace=6, gsrsearch=f"{q} filemime:image/jpeg",
            gsrlimit=n, **II)
    return sorted(d.get("query", {}).get("pages", []), key=lambda p: p.get("index", 999))


def members(cat):
    """Files directly in a Commons category; works while the search service is overloaded."""
    d = api(COMMONS, action="query", generator="categorymembers", gcmtype="file", gcmtitle=f"Category:{cat}", gcmlimit=50, **II)
    return d.get("query", {}).get("pages", [])


def plain(s):
    s = re.sub(r"<(style|script).*?</\1>", "", s or "", flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def candidate(page, min_aspect=1.15):
    title = page.get("title", "")
    ii = (page.get("imageinfo") or [None])[0]
    if not ii or page.get("missing") and not ii or ii.get("mime") != "image/jpeg" or BAD_TITLE.search(title.replace("_", " ")):
        return None
    w, h = ii.get("width", 0), ii.get("height", 0)
    if w < 800 or not h or not min_aspect <= w / h <= 2.4:
        return None
    m = {k: v.get("value", "") for k, v in (ii.get("extmetadata") or {}).items()}
    lic = plain(m.get("LicenseShortName"))
    if not lic or re.search(r"fair use|non-free|copyrighted$", lic, re.I):
        return None
    year = re.search(r"\b(1[89]\d\d|20\d\d)\b", plain(m.get("DateTimeOriginal")))
    if year and int(year[1]) < 2003:
        return None
    score = 0.0
    if re.search(r"featured|quality|valued", m.get("Assessments", ""), re.I):
        score += 6
    score += 1.5 if 1.3 <= w / h <= 1.85 else 0
    score += 1 if w >= 2400 else 0
    score += min(max((int(year[1]) if year else 2008) - 2008, 0), 12) / 8
    score += min(len(page.get("globalusage") or ()), 8) / 2  # used by many wikis = representative
    score -= 3 if FOOD.search(title) else 0
    lurl = m.get("LicenseUrl", "")
    return {"title": title, "thumb": ii.get("thumburl") or ii["url"], "page": ii.get("descriptionurl", ""),
            "author": plain(m.get("Attribution")) or plain(m.get("Artist")) or plain(m.get("Credit")) or "Unknown",
            "license": lic, "licenseUrl": "https:" + lurl if lurl.startswith("//") else lurl, "score": score}


def stem(title):
    return re.sub(r"[\d\W_]+|\b(jpe?g|img|dsc)\b", "", title.split(":", 1)[-1].lower())


def ranked(pages, min_aspect=1.15, words=()):
    """Best first, but one photo per filename series before a second one of the same series."""
    c = [x for x in (candidate(p, min_aspect) for p in pages) if x]
    for x in c:  # a title that names the place usually shows the place
        x["score"] += 2.5 if any(w.lower() in x["title"].lower() for w in words) else 0
    n = len(c)
    c = [x for _, x in sorted(enumerate(c), key=lambda t: -(t[1]["score"] - 4 * t[0] / max(n, 1)))]
    first, rest, seen = [], [], set()
    for x in c:
        s = stem(x["title"])
        (rest if s in seen else first).append(x)
        seen.add(s)
    return first + rest


def dhash(img):
    g = list(img.convert("L").resize((9, 8), Image.Resampling.LANCZOS).getdata())
    return sum(1 << (r * 8 + c) for r in range(8) for c in range(8) if g[r * 9 + c] > g[r * 9 + c + 1])


def load_json(p, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


credits = load_json(CREDITS, {})
_rej = load_json(REJECTS, {})
pins = _rej.pop("pins", {})
rejects = {k: {t.replace("_", " ") for t in v} for k, v in _rej.items()}


def save_credits():
    CREDITS.parent.mkdir(parents=True, exist_ok=True)
    tmp = CREDITS.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(sorted(credits.items())), ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, CREDITS)


def load_batches():
    items = {}
    for f in sorted(BATCH_DIR.glob("*.json")):
        try:
            for a in json.loads(f.read_text(encoding="utf-8")):
                items.setdefault(a["id"], a)
        except (ValueError, KeyError, TypeError, OSError) as e:
            print(f"SKIP {f.name}: {e}")
    return list(items.values())


def lead_images(items):
    """{id: [File titles]} : Wikidata P18 first, then the zh.wikipedia lead image. Also {id: P373}."""
    lead, cats, links = {a["id"]: [] for a in items}, {}, {"zh": {}, "en": {}, "ja": {}}
    by_q = {}
    for a in items:
        if a.get("wikidata"):
            by_q.setdefault(a["wikidata"], []).append(a["id"])
    qs = list(by_q)
    for i in range(0, len(qs), 50):
        d = api(WIKIDATA, action="wbgetentities", ids="|".join(qs[i:i + 50]), props="claims|sitelinks", sitefilter="enwiki|jawiki")
        for q, e in d.get("entities", {}).items():
            val = lambda p: [c["mainsnak"]["datavalue"]["value"] for c in e.get("claims", {}).get(p, [])
                             if c["mainsnak"].get("datavalue")]
            for aid in by_q.get(q, []):
                lead[aid] += ["File:" + v for v in val("P18")[:2]]
                for lang in ("en", "ja"):
                    if (e.get("sitelinks") or {}).get(lang + "wiki"):
                        links[lang].setdefault(e["sitelinks"][lang + "wiki"]["title"], []).append(aid)
                if val("P373"):
                    cats[aid] = val("P373")[0]
    by_t = {}
    for a in items:
        if a.get("wikiTitle"):
            by_t.setdefault(a["wikiTitle"], []).append(a["id"])
    links["zh"] = by_t
    ts = list(by_t)
    for i in range(0, len(ts), 50):
        q = api(ZHWIKI, action="query", titles="|".join(ts[i:i + 50]), prop="pageimages", piprop="name",
                pilimit=50, redirects=1).get("query", {})
        back = {}
        for m in q.get("normalized", []) + q.get("redirects", []):
            back.setdefault(m["to"], []).append(m["from"])
        for p in q.get("pages", []):
            if p.get("missing"):
                print("NO zh.wikipedia ARTICLE:", p["title"])
            names, todo = set(), [p["title"]]
            while todo:
                t = todo.pop()
                if t not in names:
                    names.add(t)
                    todo += back.get(t, [])
            if p.get("pageimage"):
                for t in names:
                    for aid in by_t.get(t, []):
                        lead[aid].append("File:" + p["pageimage"].replace("_", " "))
    return lead, cats, links


def article_images(links):
    """{id: [File titles]} of all JPEGs used in the zh, en and ja articles, 50 articles per request."""
    out = {}
    for lang, by_t in links.items():
        ts = list(by_t)
        for i in range(0, len(ts), 50):
            cont = {}
            while cont is not None:
                d = api(f"https://{lang}.wikipedia.org/w/api.php", action="query", titles="|".join(ts[i:i + 50]),
                        prop="images", imlimit=500, redirects=1, **cont)
                q = d.get("query", {})
                back = {}
                for m in q.get("normalized", []) + q.get("redirects", []):
                    back.setdefault(m["to"], []).append(m["from"])
                for p in q.get("pages", []):
                    names = {p["title"], *back.get(p["title"], [])}
                    names |= {x for n in list(names) for x in back.get(n, [])}
                    fs = ["File:" + f["title"].split(":", 1)[-1] for f in p.get("images", [])
                          if re.search(r"\.jpe?g$", f["title"], re.I) and not BAD_TITLE.search(f["title"])]
                    for aid in {x for n in names for x in by_t.get(n, [])}:
                        out.setdefault(aid, []).extend(fs)
                cont = d.get("continue")
    # Navigation and portal boxes put the same picture (Everest, Huka Falls, a mall in Taipei) into unrelated articles.
    return {k: [t for t in dict.fromkeys(v) if t not in GENERIC][:40] for k, v in out.items()}


lead_info = {}


def sources(a, lead, cats, arts, api_ok):
    """Candidate lists, produced lazily so that later API calls happen only when needed."""
    aid = a["id"]
    if pins.get(aid):
        order = [t.replace("_", " ") for t in pins[aid]]
        yield sorted(filter(None, (candidate(p, 0.5) for p in file_infos(order))), key=lambda c: order.index(c["title"]) if c["title"] in order else 99)
    if lead.get(aid):
        yield ranked([lead_info[t] for t in dict.fromkeys(lead[aid]) if t in lead_info], 0.95)
    names = list(dict.fromkeys(c.replace("_", " ").removeprefix("Category:") for c in (a.get("commonsCategory"), cats.get(aid)) if c))
    words = [w for w in [*names, a.get("wikiTitle"), a["name"], a.get("nameEn")] if w and len(w) > 1]
    words += [w.replace("臺", "台") for w in words if "臺" in w]
    if arts.get(aid):
        yield ranked([lead_info[t] for t in arts[aid] if t in lead_info], words=words)
    if not api_ok:
        return
    for c in names:
        yield ranked(members(c), words=words)
    for c in names:
        yield ranked(search(f'incategory:"{c}" {c}') or search(f'incategory:"{c}"'), words=words)
    for c in names:
        yield ranked(search(f'deepcat:"{c}"'), words=words)
    # Free-text search returns famous places elsewhere, so the file name must name this place.
    core = re.split("[・（(與 ]", a["name"])[0]
    near = [w.lower() for w in (*words, core, core.replace("臺", "台")) if len(w) > 1]
    for q in filter(None, (a.get("commonsQuery"), f'"{core}"')):
        yield ranked([p for p in search(q, 20) if any(w in p["title"].replace("_", " ").lower() for w in near)])


def fetch_one(a, lead, cats, arts, limit, api_ok=True):
    aid = a["id"]
    slots, hashes, used = [], [], set(rejects.get(aid, ()))
    for n in range(limit):
        p = IMG_DIR / f"{aid}_{n}.jpg"
        c = credits.get(p.name)
        if p.exists() and c and c["title"] not in used:
            used.add(c["title"])
            hashes.append(dhash(Image.open(p)))
        else:
            slots.append(p)
    if not slots:
        return limit
    for cands in sources(a, lead, cats, arts, api_ok):
        for c in cands:
            if not slots:
                break
            if c["title"] in used:
                continue
            used.add(c["title"])
            r = get(c["thumb"])
            if not r:
                continue
            try:
                img = Image.open(io.BytesIO(r.content)).convert("RGB")
            except OSError:
                continue
            if img.width > 960:
                img = img.resize((960, round(img.height * 960 / img.width)), Image.Resampling.LANCZOS)
            if ImageStat.Stat(img.convert("HSV").split()[1]).mean[0] < 9:  # black and white scan
                continue
            h = dhash(img)
            if any(bin(h ^ o).count("1") <= 8 for o in hashes):  # near duplicate
                continue
            hashes.append(h)
            p = slots.pop(0)
            img.save(p, "JPEG", quality=82, optimize=True, progressive=True)
            with lock:
                credits[p.name] = {k: c[k] for k in ("title", "page", "author", "license", "licenseUrl")}
                save_credits()
        if not slots:
            break
    for p in slots if api_ok else ():  # leftovers of a rejected picture with no replacement
        p.unlink(missing_ok=True)
        with lock:
            if credits.pop(p.name, None):
                save_credits()
    return limit - len(slots)


def incomplete(a):
    names = [f"{a['id']}_{n}.jpg" for n in range(TARGET)]
    return any(not (IMG_DIR / n).exists() or n not in credits or credits[n]["title"] in rejects.get(a["id"], ()) for n in names)


def learn(titles):
    """Fetch metadata of the files not known yet, 50 per request, and keep it on disk."""
    want = sorted(set(titles) - set(lead_info))
    for i in range(0, len(want), 50):
        for t in want[i:i + 50]:
            lead_info.setdefault(t, {"title": t})
        for p in file_infos(want[i:i + 50]):
            if p.get("title") and p.get("imageinfo"):
                p["globalusage"] = [0] * len(p.get("globalusage") or ())
                lead_info[p["title"]] = p
        CACHE.write_text(json.dumps(lead_info, ensure_ascii=False), encoding="utf-8")
        print(f"{time.strftime('%H:%M:%S')} metadata {min(i + 50, len(want))}/{len(want)}", flush=True)


def run(todo, lead, cats, arts, limit, api_ok=True):
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as ex:
        futs = {ex.submit(fetch_one, a, lead, cats, arts, limit, api_ok): a["id"] for a in todo}
        for f in concurrent.futures.as_completed(futs):
            try:
                print(f"{time.strftime('%H:%M:%S')} [{futs[f]}] {f.result()}/{limit}", flush=True)
            except Exception as e:
                print(f"ERROR {futs[f]}: {e!r}", flush=True)


def one_pass(ids):
    """Returns (pictures present afterwards, attractions still short)."""
    global pins
    rej = load_json(REJECTS, {})
    pins = rej.pop("pins", {})
    rejects.clear()
    rejects.update({k: {t.replace("_", " ") for t in v} for k, v in rej.items()})
    items = [a for a in load_batches() if not ids or a["id"] in ids]
    todo = [a for a in items if incomplete(a)]
    print(f"{time.strftime('%H:%M:%S')} {len(items)} attractions, {len(todo)} need pictures", flush=True)
    if not todo:
        return len(credits), 0
    lead, cats, links = lead_images(todo)
    learn(t for v in lead.values() for t in v)
    run(todo, lead, cats, {}, 1, api_ok=False)
    arts = article_images(links)
    learn(t for v in arts.values() for t in v)
    run(todo, lead, cats, arts, 1)
    run(todo, lead, cats, arts, TARGET)
    low = {a["id"]: sum((IMG_DIR / f"{a['id']}_{n}.jpg").exists() for n in range(TARGET)) for a in todo if incomplete(a)}
    print(f"{time.strftime('%H:%M:%S')} pass finished, {len(credits)} pictures; fewer than {TARGET}: {low}", flush=True)
    return len(credits), len(low)


def main():
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    lead_info.update(load_json(CACHE, {}))
    ids = [x for x in sys.argv[1:] if not x.startswith("--")]
    before, idle = -1, 0
    while True:
        n, low = one_pass(ids)
        idle = idle + 1 if n == before else 0
        before = n
        if "--loop" not in sys.argv or idle >= 3:
            break
        time.sleep(30)
    print("finished", flush=True)


if __name__ == "__main__":
    main()
