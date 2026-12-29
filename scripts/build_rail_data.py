"""Build data/rail_lines.json, rail_stations.json, rail_train_types.json for Taiwan from OpenStreetMap.

python scripts/build_rail_data.py          build everything from scripts/raw_osm/ (downloads when missing)
python scripts/build_rail_data.py --link   only recompute regs + nearAtts in the existing files
"""
from __future__ import annotations

import heapq
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = Path(__file__).resolve().parent / "raw_osm"
ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
HEAD = "[out:json][timeout:90][bbox:21.8,119.9,25.4,122.1];"
QUERIES = {
    "routes.json": HEAD + 'relation[type=route][route~"^(train|railway|subway|light_rail|tram|aerialway|monorail)$"];out geom;',
    "ways.json": HEAD + '(way[railway~"^(rail|narrow_gauge|light_rail|subway|tram|miniature|construction)$"][!service];'
                        'way[aerialway~"gondola|cable_car"];);out geom;',
    "stations.json": HEAD + '(nwr[railway~"^(station|halt|tram_stop|stop|construction|proposed)$"];nwr[aerialway=station];);out center;',
}

HSR, TRA = "台灣高鐵", "台灣鐵路公司"
TPE, NTM, TYM, TCM, KRT = "台北捷運公司", "新北捷運公司", "桃園捷運公司", "台中捷運公司", "高雄捷運公司"
AFR, FOR, TSC = "阿里山林業鐵路及文化資產管理處", "林業及自然保育署", "台灣糖業公司"
TRA_BLUE = "#1d4f91"


def L(name, op, cat, rc, col, rels, stns, km, **kw):
    """rels: OSM relation ids whose ways are preferred; stns: names in running order (None = stops of rels[0])."""
    return dict(name=name, op=op, cat=cat, rc=rc, col=col, rels=rels,
                stns=stns.split() if stns else None, okm=km, **kw)


LINES = [
    L("台灣高速鐵路", HSR, "hsr", "11", "#c35617", [4500371], "南港 台北 板橋 桃園 新竹 苗栗 台中 彰化 雲林 嘉義 台南 左營", 350),
    L("縱貫線北段", TRA, "tra", "12", TRA_BLUE, [5867234, 5867233],
      "基隆 三坑 八堵 七堵 百福 五堵 汐止 汐科 南港 松山 臺北 萬華 板橋 浮洲 樹林 南樹林 山佳 鶯歌 鳳鳴 桃園 內壢 中壢 平鎮 埔心 "
      "楊梅 富岡 新富 北湖 湖口 新豐 竹北 北新竹 新竹 三姓橋 香山 崎頂 竹南", 125.4),
    L("臺中線（山線）", TRA, "tra", "12", "#e07a1f", [5571202],
      "竹南 造橋 豐富 苗栗 南勢 銅鑼 三義 泰安 后里 豐原 栗林 潭子 頭家厝 松竹 太原 精武 臺中 五權 大慶 烏日 新烏日 成功 彰化", 85.5),
    L("海岸線（海線）", TRA, "tra", "12", "#0091c8", [1827334],
      "竹南 談文 大山 後龍 龍港 白沙屯 新埔 通霄 苑裡 日南 大甲 臺中港 清水 沙鹿 龍井 大肚 追分 彰化", 90.2),
    L("縱貫線南段", TRA, "tra", "12", TRA_BLUE, [5867234, 5867233],
      "彰化 花壇 大村 員林 永靖 社頭 田中 二水 林內 石榴 斗六 斗南 石龜 大林 民雄 嘉北 嘉義 水上 南靖 後壁 新營 柳營 林鳳營 隆田 拔林 "
      "善化 南科 新市 永康 大橋 臺南 保安 仁德 中洲 大湖 路竹 岡山 橋頭 楠梓 新左營 左營 內惟 美術館 鼓山 三塊厝 高雄", 193.7),
    L("屏東線", TRA, "tra", "12", "#7a5ea8", [1827336],
      "高雄 民族 科工館 正義 鳳山 後庄 九曲堂 六塊厝 屏東 歸來 麟洛 西勢 竹田 潮州 崁頂 南州 鎮安 林邊 佳冬 東海 枋寮", 61.3),
    L("南迴線", TRA, "tra", "12", "#00857c", [5571467],
      "枋寮 加祿 內獅 枋山 大武 瀧溪 金崙 太麻里 知本 康樂 臺東", 97.7),
    L("臺東線", TRA, "tra", "12", "#3a9a4b", [5571509, 21055406],
      "花蓮 吉安 志學 平和 壽豐 豐田 林榮新光 南平 鳳林 萬榮 光復 大富 富源 瑞穗 三民 玉里 東里 東竹 富里 池上 海端 關山 瑞和 瑞源 "
      "鹿野 山里 臺東", 151.9),
    L("北迴線", TRA, "tra", "12", "#c23b6b", [5867230, 5872818],
      "蘇澳新 永樂 東澳 南澳 武塔 漢本 和平 和仁 崇德 新城 景美 北埔 花蓮", 79.2),
    L("宜蘭線", TRA, "tra", "12", "#b8860b", [5867232, 5867231],
      "八堵 暖暖 四腳亭 瑞芳 猴硐 三貂嶺 牡丹 雙溪 貢寮 福隆 石城 大里 大溪 龜山 外澳 頭城 頂埔 礁溪 四城 宜蘭 二結 中里 羅東 冬山 "
      "新馬 蘇澳新 蘇澳", 93.6),
    L("平溪線", TRA, "tra", "12", "#d35d2e", [5149859, 10303797], "三貂嶺 大華 十分 望古 嶺腳 平溪 菁桐", 12.9),
    L("深澳線", TRA, "tra", "12", "#2a7fba", [5149860], "瑞芳 海科館 八斗子", 4.7),
    L("內灣線", TRA, "tra", "12", "#4f8a3c", [5207992, 11749647], "新竹 北新竹 千甲 新莊 竹中 上員 榮華 竹東 橫山 九讚頭 合興 富貴 內灣", 27.9),
    L("六家線", TRA, "tra", "12", "#8a6fb5", [5224214, 5224213], "竹中 六家", 3.1),
    L("集集線", TRA, "tra", "12", "#a0522d", [5224252], "二水 源泉 濁水 龍泉 集集 水里 車埕", 29.7),
    L("沙崙線", TRA, "tra", "12", "#d4a017", [4252440, 4252441], "中洲 長榮大學 沙崙", 5.3),
    L("成追線", TRA, "tra", "12", "#6b7a8f", [5224215], "成功 追分", 2.2),

    L("文湖線", TPE, "metro", "15", "#c48c31", [447449], None, 25.1),
    L("淡水信義線", TPE, "metro", "14", "#e3002c", [5378981], None, 30.8),
    L("新北投支線", TPE, "metro", "14", "#fd92a3", [2665129], None, 1.2),
    L("松山新店線", TPE, "metro", "14", "#008659", [4250357], None, 21.5),
    L("小碧潭支線", TPE, "metro", "14", "#cfdb00", [4250381], None, 1.9),
    L("中和新蘆線（迴龍）", TPE, "metro", "14", "#f8b61c", [4250355], None, 23.0),
    L("中和新蘆線（蘆洲）", TPE, "metro", "14", "#f8b61c", [4250354], None, 20.0),
    L("板南線", TPE, "metro", "14", "#0070bd", [199038], None, 26.6),
    L("環狀線", NTM, "metro", "15", "#ffdb00", [3322093], None, 15.4),
    L("三鶯線", NTM, "metro", "15", "#79bce8", [5341250], None, 14.3),
    L("桃園機場捷運", TYM, "metro", "14", "#8246af", [2108764], None, 53.1),
    L("台中捷運綠線", TCM, "metro", "15", "#8ec31c", [11330355], None, 16.7),
    L("高雄捷運紅線", KRT, "metro", "14", "#e20b65", [6825396], None, 32.7),
    L("高雄捷運橘線", KRT, "metro", "14", "#faa73f", [6825570], None, 14.4),

    L("淡海輕軌綠山線", NTM, "lrt", "21", "#e5554f", [9154524], None, 7.3),
    L("淡海輕軌藍海線", NTM, "lrt", "21", "#e5554f", [5990742, 9154524],
      "紅樹林 竿蓁林 淡金鄧公 淡江大學 淡金北新 新市一路 淡水行政中心 濱海義山 濱海沙崙 臺北海洋大學 沙崙 淡水漁人碼頭", 9.0),
    L("安坑輕軌", NTM, "lrt", "21", "#c3b091", [15443526], None, 7.5),
    L("高雄環狀輕軌", KRT, "lrt", "21", "#81c03a", [6826886], None, 22.1, loop=True),

    L("阿里山線（本線）", AFR, "forest", "22", "#b5332e", [5570989],
      "嘉義 北門 鹿麻產 竹崎 木屐寮 樟腦寮 獨立山 梨園寮 交力坪 水社寮 奮起湖 多林 十字路 二萬平 神木 阿里山", 71.4),
    L("沼平線", AFR, "forest", "22", "#d98324", [6836575], "阿里山 沼平", 1.3),
    L("祝山線", AFR, "forest", "22", "#c2547d", [6836584, 6836575, 10976583], "阿里山 沼平 對高岳 祝山", 6.3),
    L("神木線", AFR, "forest", "22", "#4d7c4a", [6836562, 5570989], "阿里山 神木", 1.7),
    L("太平山蹦蹦車", FOR, "forest", "22", "#3f7d58", [], "太平山 茂興", 3.0, way_names=["蹦蹦車道"]),
    L("烏來台車", FOR, "forest", "22", "#b0702f", [], "烏來 瀑布", 1.6, way_names=["烏來台車", "烏來台車隧道"]),

    L("溪湖糖廠五分車", TSC, "forest", "22", "#8c6d3f", [], "溪湖 草埔", 1.9, way_names=["溪湖糖廠蒸汽觀光五分車"]),
    L("烏樹林五分車", TSC, "forest", "22", "#8c6d3f", [], "烏樹林 新頂埤", 2.4,
      way_names=["烏樹林糖廠烏樹林線", "烏樹林糖廠白河線", "臺糖鐵路新港東線"]),
    L("新營五分車（學甲線）", TSC, "forest", "22", "#8c6d3f", [], "中興車站 火燒店車站", 2.5,
      way_names=["台糖鐵路學甲線", "臺糖鐵路學甲線", "急水溪橋", "台糖鐵路新岸線"],
      way_ids=[349145458, 1465997532, 1465997533, 1342599886, 1465789424]),
    L("蒜頭糖廠五分車", TSC, "forest", "22", "#8c6d3f", [], "故宮南院 蒜頭車站 五分車高鐵站", 5.0, way_names=["蒜頭蔗埕文化園區五分車"]),
    L("橋頭糖廠五分車", TSC, "forest", "22", "#8c6d3f", [], "捷運橋頭糖廠站 高雄花卉農園中心站", 1.5, way_names=["高雄花卉農園中心五分車"]),

    L("貓空纜車", TPE, "cable", "13", "#00afe2", [17787820], "動物園 動物園南 指南宮 貓空", 4.0),
    L("日月潭纜車", "日月潭纜車公司", "cable", "13", "#96d2f3", [], "日月潭端車站 九族端車站", 1.9, way_names=["日月潭纜車"]),
]

# Alternative spellings in OSM -> name used here
ALIAS = {"新城 (太魯閣)": "新城", "富貴(南河)": "富貴", "鹿滿(鹿麻產)": "鹿麻產", "左營(舊城)": "左營",
         "左營（舊城）": "左營", "基隆車站": "基隆",
         "捷運橋頭糖廠站": "橋頭糖廠"}
HSR_PREFIX = {"桃園", "新竹", "苗栗", "台中", "彰化", "雲林", "嘉義", "台南", "左營"}
# Final display names, keyed by (merge key)
DISPLAY = {"臺北": "台北車站", "新城": "新城（太魯閣）", "蒜頭": "蒜頭", "中興": "中興", "火燒店": "火燒店",
           "五分車高鐵": "高鐵嘉義（五分車）", "高雄花卉農園中心": "高雄花卉農園中心", "日月潭端": "日月潭", "九族端": "九族文化村"}


# ---------------------------------------------------------------- helpers from JapanMap
def point_line_dist_sq(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == 0.0 and dy == 0.0:
        return (p[0] - a[0]) ** 2 + (p[1] - a[1]) ** 2
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return (p[0] - a[0] - t * dx) ** 2 + (p[1] - a[1] - t * dy) ** 2


def douglas_peucker(pts, tol):
    if len(pts) <= 2:
        return pts
    stack, keep = [(0, len(pts) - 1)], [False] * len(pts)
    keep[0] = keep[-1] = True
    while stack:
        s, e = stack.pop()
        max_d, idx = -1.0, -1
        for i in range(s + 1, e):
            d = point_line_dist_sq(pts[i], pts[s], pts[e])
            if d > max_d:
                max_d, idx = d, i
        if max_d > tol * tol and idx != -1:
            keep[idx] = True
            stack += [(s, idx), (idx, e)]
    return [p for p, k in zip(pts, keep) if k]


def haversine_km(lon1, lat1, lon2, lat2):
    a = (math.sin(math.radians(lat2 - lat1) / 2) ** 2
         + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 12742.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def km(a, b):
    return haversine_km(a[0], a[1], b[0], b[1])


# ---------------------------------------------------------------- raw data
def fetch_raw():
    import httpx
    RAW.mkdir(parents=True, exist_ok=True)
    for name, q in QUERIES.items():
        fp = RAW / name
        for attempt in range(9):
            if fp.exists():
                break
            try:
                r = httpx.post(ENDPOINTS[attempt % 3], data={"data": q},
                               headers={"User-Agent": "TaiwanMapBuilder/1.0"}, timeout=120)
                if r.status_code == 200 and r.json().get("elements"):
                    fp.write_bytes(r.content)
            except Exception as exc:  # network hiccup: try the next instance
                print("retry", name, exc)
                time.sleep(2)
        if not fp.exists():
            raise SystemExit(f"could not download {name}")


def load(name):
    return json.loads((RAW / name).read_text(encoding="utf-8"))["elements"]


def norm(name):
    name = ALIAS.get(name, name)
    for suf in ("火車站", "車站", "站"):
        if name.endswith(suf) and len(name) > len(suf) + 1:
            name = name[: -len(suf)]
            break
    return name.replace("台", "臺")


# ---------------------------------------------------------------- track routing
def build_graph(pref, other):
    """Nodes are exact OSM coordinates (shared by connected ways); preferred ways are cheap."""
    g = defaultdict(list)
    prefn = set()

    def add(way, w, isp):
        for a, b in zip(way, way[1:]):
            n = max(1, math.ceil(km(a, b) / 0.04)) if isp else 1
            pts = [a] + [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(1, n)] + [b]
            for p, q in zip(pts, pts[1:]):
                d = km(p, q)
                g[p].append((q, d * w, d))
                g[q].append((p, d * w, d))
            if isp:
                prefn.update(pts)
    for w in pref:
        add(w, 1.0, True)
    for w in other:
        add(w, 5.0, False)
    # bridge tiny mapping gaps between way ends
    ends = [p for w in pref for p in (w[0], w[-1])]
    for i, a in enumerate(ends):
        for b in ends[i + 1:]:
            if a != b and abs(a[0] - b[0]) < 4e-4 and abs(a[1] - b[1]) < 4e-4:
                d = km(a, b)
                g[a].append((b, d * 30 + 0.2, d))
                g[b].append((a, d * 30 + 0.2, d))
    return g, prefn


def trace(g, prefn, waypoints, report, radius=0.15):
    """Viterbi over candidate track nodes near each station; returns one path per consecutive station pair."""
    cands = []
    for name, p in waypoints:
        near = sorted((km(p, n), n) for n in prefn if abs(n[0] - p[0]) < 0.006 and abs(n[1] - p[1]) < 0.006)
        if not near:
            near = sorted((km(p, n), n) for n in prefn)[:1]
        best = near[0][0]
        if best > 0.15:
            report.append(f"{name} is {best * 1000:.0f} m from track")
        cands.append({n: d for d, n in near if d <= max(radius, best + 0.03)})
    cost = {n: 4 * d for n, d in cands[0].items()}
    layers = []
    for i in range(1, len(cands)):
        target = set(cands[i])
        dist, prev, src = dict(cost), {}, set(cost)
        pq = [(c, n) for n, c in cost.items()]
        heapq.heapify(pq)
        done = set()
        while pq and target - done:
            c, n = heapq.heappop(pq)
            if n in done:
                continue
            done.add(n)
            for m, w, _ in g[n]:
                if c + w < dist.get(m, 1e18):
                    dist[m] = c + w
                    prev[m] = n
                    heapq.heappush(pq, (c + w, m))
        reached = {n: dist[n] + 4 * cands[i][n] for n in target if n in done}
        if not reached:
            report.append(f"NO TRACK between {waypoints[i - 1][0]} and {waypoints[i][0]}: straight line used")
            a = min(cost, key=cost.get)
            reached = {n: cost[a] + 10 + 4 * d for n, d in cands[i].items()}
            prev = {n: a for n in reached}
        layers.append(prev)
        cost = reached
    end = min(cost, key=cost.get)
    out = []
    for i in range(len(layers) - 1, -1, -1):
        path, n = [end], end
        # walk back until we hit a node that belongs to the previous layer with no predecessor
        while n in layers[i]:
            n = layers[i][n]
            path.append(n)
        path.reverse()
        out.append(path)
        end = n
    return out[::-1]


def main():
    fetch_raw()
    routes = {r["id"]: r for r in load("routes.json")}
    ways, name_ways = [], defaultdict(list)
    for w in load("ways.json"):
        t = w["tags"]
        pts = [(p["lon"], p["lat"]) for p in w["geometry"]]
        if t.get("railway") != "construction":
            ways.append((w["id"], t.get("railway") or "aerial", pts))
            name_ways[t.get("name")].append((w["id"], pts))

    osm_stn = defaultdict(list)   # norm name -> [(lon, lat, isStation)]
    all_stn = []
    for s in load("stations.json"):
        t = s["tags"]
        kind = t.get("railway") or t.get("aerialway")
        if kind in ("construction", "proposed") or not t.get("name"):
            continue
        c = s.get("center") or s
        if "lon" in c:
            osm_stn[norm(t["name"])].append((c["lon"], c["lat"], kind in ("station", "halt")))
            if kind in ("station", "halt"):
                all_stn.append((norm(t["name"]), c["lon"], c["lat"], t.get("operator", "")))
    node_names = {}
    for s in load("stations.json"):
        if s["type"] == "node" and s["tags"].get("name"):
            node_names[s["id"]] = s["tags"]["name"]

    only = {a for a in sys.argv[1:] if not a.startswith("--")}   # optional category filter
    specs = [l for l in LINES if not only or l["cat"] in only]
    lines_out, hubs = [], []
    for lid, sp in enumerate(specs):
        report = []
        pref_ids, pref = set(), []
        for rid in sp["rels"]:
            for m in routes[rid]["members"]:
                if m["type"] == "way" and m.get("geometry") and "platform" not in m["role"] and m["ref"] not in pref_ids:
                    pref_ids.add(m["ref"])
                    pref.append([(p["lon"], p["lat"]) for p in m["geometry"] if p])
        for nm in sp.get("way_names", []):
            for wid, pts in name_ways[nm]:
                pref_ids.add(wid)
                pref.append(pts)
        for wid, _, pts in ways:
            if wid in sp.get("way_ids", ()):
                pref_ids.add(wid)
                pref.append(pts)
        xs = [p[0] for w in pref for p in w]
        ys = [p[1] for w in pref for p in w]
        x0, x1, y0, y1 = min(xs) - .02, max(xs) + .02, min(ys) - .02, max(ys) + .02
        kinds = {"hsr": {"rail"}, "tra": {"rail"}, "metro": {"subway", "light_rail"}, "lrt": {"light_rail", "tram"},
                 "forest": {"narrow_gauge"}, "cable": {"aerial"}}[sp["cat"]]
        other = [p for wid, k, p in ways if wid not in pref_ids and k in kinds
                 and x0 < p[0][0] < x1 and y0 < p[0][1] < y1]
        g, prefn = build_graph(pref, other)
        grid = defaultdict(list)
        for n in prefn:
            grid[(int(n[0] * 200), int(n[1] * 200))].append(n)

        def dtrack(x, y):
            gx, gy = int(x * 200), int(y * 200)
            return min((km((x, y), n) for i in (-1, 0, 1) for j in (-1, 0, 1) for n in grid.get((gx + i, gy + j), ())),
                       default=9.9)

        # ordered station waypoints
        wps = []
        if sp["stns"] is None:
            for m in routes[sp["rels"][0]]["members"]:
                if m["type"] == "node" and "stop" in m["role"]:
                    nm = node_names.get(m["ref"])
                    if not nm:
                        report.append(f"unnamed stop node {m['ref']}")
                        continue
                    if not wps or norm(wps[-1][0]) != norm(nm):
                        wps.append((nm, (m["lon"], m["lat"])))
            if sp.get("loop") and norm(wps[0][0]) == norm(wps[-1][0]):
                wps.pop()
        else:
            for nm in sp["stns"]:
                c = sorted((dtrack(x, y) - (0.1 if st else 0), x, y) for x, y, st in osm_stn.get(norm(nm), ()))
                if not c or c[0][0] > 0.6:
                    report.append(f"MISSING station {nm} {c[:1]}")
                    continue
                wps.append((nm, (c[0][1], c[0][2])))
        # cross-check: OSM stations beside the preferred track that are not listed
        have = {norm(n) for n, _ in wps}

        legs = trace(g, prefn, wps + ([wps[0]] if sp.get("loop") else []), report)
        tol = {"hsr": 0.00015, "tra": 0.00012}.get(sp["cat"], 0.00004)
        length = sum(km(a, b) for leg in legs for a, b in zip(leg, leg[1:]))
        onpath = [p for leg in legs for p in leg]
        for nm, x, y, op in all_stn:
            if nm not in have and any(abs(p[0] - x) < 6e-4 and abs(p[1] - y) < 6e-4 for p in onpath):
                report.append(f"OSM station beside track not listed: {nm} ({op})")

        def flat(ls):
            pts = []
            for leg in ls:
                s = douglas_peucker(leg, tol)
                pts += s if not pts else s[1:]
            r = []
            for x, y in pts:
                q = [round(x, 5), round(y, 5)]
                if r[-2:] != q:
                    r += q
            return r
        # Loop: the closing leg goes first so the front end does not trace the whole circle backwards
        segs = [flat(legs[-1:]), flat(legs[:-1])] if sp.get("loop") else [flat(legs)]
        ax = [v for s in segs for v in s[::2]]
        ay = [v for s in segs for v in s[1::2]]
        snapped = [legs[0][0]] + [leg[-1] for leg in legs]
        for (nm, _), p in zip(wps, snapped):
            key = norm(nm)
            if sp["cat"] == "hsr" and nm in HSR_PREFIX:
                key = "高鐵" + key
            if key == "左營" and sp["name"] == "高雄捷運紅線":
                key = "高鐵左營"
            hubs.append((key, nm, p, lid))
        lines_out.append({
            "id": lid, "name": sp["name"], "op": sp["op"], "cat": sp["cat"], "rc": sp["rc"], "col": sp["col"],
            "km": round(length, 1), "regs": [], "bbox": [min(ax), min(ay), max(ax), max(ay)],
            "segs": segs, "stns": [], "nearAtts": [],
        })
        off = 100 * (length / sp["okm"] - 1)
        print(f"{lid:2} {sp['name']} stns={len(wps)} km={length:.1f} official={sp['okm']} ({off:+.0f}%) pts={sum(map(len, segs)) // 2}")
        for r in report:
            print("     !", r)

    # one entry per physical interchange: same name within 600 m
    groups = []
    for key, nm, p, lid in hubs:
        for gr in groups:
            if gr["key"] == key and km(gr["pts"][0], p) < 0.6:
                gr["pts"].append(p)
                break
        else:
            shown = DISPLAY.get(key) or (key.replace("臺", "台") if key.startswith("高鐵") else ALIAS.get(nm, nm))
            gr = {"key": key, "name": shown, "pts": [p], "lines": []}
            groups.append(gr)
        if lid not in gr["lines"]:
            gr["lines"].append(lid)
        lines_out[lid]["stns"].append(groups.index(gr))
    stations = [[gr["name"], round(sum(p[0] for p in gr["pts"]) / len(gr["pts"]), 5),
                 round(sum(p[1] for p in gr["pts"]) / len(gr["pts"]), 5), sorted(gr["lines"])] for gr in groups]
    print("hubs:", [(s[0], len(s[3])) for s in stations if len(s[3]) > 1])

    link(lines_out, stations)
    write(lines_out, stations)
    dump("rail_train_types.json", train_types(lines_out))


# ---------------------------------------------------------------- train types
def train_types(lines):
    def T(zh, en, tier="local", paid=0):
        return [zh, zh, en, tier, paid]
    local, rapid = T("區間車", "Local"), T("區間快車", "Fast Local", "rapid")
    puyuma, taroko = T("普悠瑪號", "Puyuma Express", "ltd", 1), T("太魯閣號", "Taroko Express", "ltd", 1)
    tc3000, tzechiang = T("新自強號（EMU3000）", "Tze-Chiang EMU3000", "ltd", 1), T("自強號", "Tze-Chiang Express", "ltd", 1)
    chukuang = T("莒光號", "Chu-Kuang Express", "exp", 1)
    west = [puyuma, taroko, tc3000, tzechiang, chukuang, rapid, local]
    south = [puyuma, tc3000, tzechiang, chukuang, rapid, local]
    # checked against the TRA open-data timetable (ods.trc.com.tw) for 2026-12-30, 2027-01-02 and 2027-01-03
    mountain, coast = [puyuma, tc3000, tzechiang, rapid, local], south
    taitung = [puyuma, tc3000, chukuang, rapid, local]
    allstop = [T("各站停車", "All Stops")]
    forest = T("阿里山林鐵列車", "Alishan Forest Railway Train", "sight", 1)
    table = {
        "台灣高速鐵路": [T("直達車（1字頭）", "Express (100 series)", "shink", 1),
                    T("半直達車（2・3・6字頭）", "Semi-Express (200/300/600 series)", "ltd", 1),
                    T("各站停車（8字頭）", "All Stops (800 series)", "exp", 1)],
        "縱貫線北段": west, "縱貫線南段": south, "臺中線（山線）": mountain,
        "海岸線（海線）": coast,
        "屏東線": south, "南迴線": [T("藍皮解憂號", "Breezy Blue", "sight", 1), *taitung],
        "臺東線": taitung, "北迴線": west, "宜蘭線": west,
        "集集線": [rapid, local], "沙崙線": [rapid, local],
        "桃園機場捷運": [T("直達車", "Express", "exp"), T("普通車", "Commuter", "local")],
        "祝山線": [T("祝山觀日列車", "Zhushan Sunrise Train", "sight", 1)],
        "太平山蹦蹦車": [T("蹦蹦車", "Bong-Bong Train", "sight", 1)],
        "烏來台車": [T("觀光台車", "Wulai Scenic Train", "sight", 1)],
        **{n: [T("觀光五分車", "Sugar Railway Tourist Train", "sight", 1)] for n in
           ("溪湖糖廠五分車", "烏樹林五分車", "新營五分車（學甲線）", "蒜頭糖廠五分車", "橋頭糖廠五分車")},
        "貓空纜車": [T("一般車廂", "Standard Cabin", "sight", 1), T("水晶車廂（貓纜之眼）", "Crystal Cabin", "sight", 1)],
        "日月潭纜車": [T("纜車", "Ropeway", "sight", 1)],
    }
    out = {}
    for l in lines:
        default = {"tra": [local], "forest": [forest]}.get(l["cat"], allstop)
        out[str(l["id"])] = table.get(l["name"], default)
    return out


# ---------------------------------------------------------------- regions + nearby attractions
REGION_OF = {}
for _reg, _codes in {"north": "01 02 03 04 05 06 07", "central": "08 09 10 11 12", "south": "13 14 15 16 17",
                     "east": "18 19", "islands": "20 21 22"}.items():
    for _c in _codes.split():
        REGION_OF[_c] = _reg


def load_polys():
    polys = []
    for fp in sorted((DATA / "muni").glob("*.geojson")):
        for f in json.loads(fp.read_text(encoding="utf-8"))["features"]:
            geo = f["geometry"]
            for poly in ([geo["coordinates"]] if geo["type"] == "Polygon" else geo["coordinates"]):
                ring = poly[0]
                rx, ry = [p[0] for p in ring], [p[1] for p in ring]
                polys.append((min(rx), min(ry), max(rx), max(ry), ring, REGION_OF.get(fp.stem, ""),
                              str(f["properties"].get("muniCode", ""))))
    return polys


def region_at(polys, x, y):
    for x0, y0, x1, y1, ring, reg, _ in polys:
        if x0 <= x <= x1 and y0 <= y <= y1:
            inside = False
            for (ax, ay), (bx, by) in zip((p[:2] for p in ring), (p[:2] for p in ring[1:] + ring[:1])):
                if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                    inside = not inside
            if inside:
                return reg
    # just off a simplified coastline: nearest vertex
    return min(polys, key=lambda p: min((q[0] - x) ** 2 + (q[1] - y) ** 2 for q in p[4]))[5]


def link(lines, stations):
    """Fill regs and nearAtts in place (same ~4.5 km rule and 18-item cap as JapanMap)."""
    polys = load_polys()
    order = ["north", "central", "south", "east", "islands"]
    if polys:
        reg = [region_at(polys, s[1], s[2]) for s in stations]
        for l in lines:
            l["regs"] = sorted({reg[i] for i in l["stns"]} - {""}, key=order.index)
    fp = DATA / "attractions.json"
    if not fp.exists():
        print("attractions.json not there yet: nearAtts left empty, run --link later")
        return
    atts = [(a["id"], float(a["lon"]), float(a["lat"])) for a in json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(a.get("lat"), (int, float)) and isinstance(a.get("lon"), (int, float))]
    for l in lines:
        near = []
        for aid, x, y in atts:
            d = min((x - stations[i][1]) ** 2 + (y - stations[i][2]) ** 2 for i in l["stns"])
            if d <= 0.048 ** 2:
                near.append((d, aid))
        l["nearAtts"] = [aid for _, aid in sorted(near)[:18]]
    print("nearAtts:", {l["name"]: len(l["nearAtts"]) for l in lines})


def dump(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def write(lines, stations):
    dump("rail_lines.json", {"meta": {"source": "OpenStreetMap contributors (ODbL)", "lineCount": len(lines),
                                      "stationCount": len(stations)}, "lines": lines})
    dump("rail_stations.json", stations)
    print(f"{len(lines)} lines, {len(stations)} stations, "
          f"rail_lines.json {(DATA / 'rail_lines.json').stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    if "--link" in sys.argv:
        _l = json.loads((DATA / "rail_lines.json").read_text(encoding="utf-8"))["lines"]
        _s = json.loads((DATA / "rail_stations.json").read_text(encoding="utf-8"))
        link(_l, _s)
        write(_l, _s)
    else:
        main()
