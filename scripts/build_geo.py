"""Build data/muni/*.geojson and data/prefectures_light.geojson from the taiwan-atlas TopoJSON (NLSC boundaries).

Source: https://cdn.jsdelivr.net/npm/taiwan-atlas/towns-10t.json (saved in scripts/raw_topo/).
Arcs are simplified before rings are assembled, so neighbours share identical borders.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "scripts" / "raw_topo" / "towns-10t.json"
RAW_URL = "https://cdn.jsdelivr.net/npm/taiwan-atlas/towns-10t.json"
DATA = ROOT / "data"
MUNI = DATA / "muni"

COUNTIES = ["臺北市", "新北市", "基隆市", "桃園市", "新竹市", "新竹縣", "宜蘭縣", "苗栗縣", "臺中市", "彰化縣", "南投縣",
            "雲林縣", "嘉義市", "嘉義縣", "臺南市", "高雄市", "屏東縣", "花蓮縣", "臺東縣", "澎湖縣", "金門縣", "連江縣"]
CODE = {n: f"{i:02d}" for i, n in enumerate(COUNTIES, 1)}
FINE = {"01", "03", "05", "13", "20", "21", "22"}
EPS_FINE, EPS_MUNI, EPS_LIGHT = 0.0002, 0.0005, 0.002
MIN_AREA_LIGHT = 2.7e-5  # deg^2, about 0.3 km^2


def tai(s: str) -> str:
    return s.replace("台", "臺")


def dp(pts, eps):
    if len(pts) <= 2 or eps <= 0:
        return pts
    keep = {0, len(pts) - 1}
    stack = [(0, len(pts) - 1)]
    while stack:
        s, e = stack.pop()
        (x1, y1), (x2, y2) = pts[s], pts[e]
        dx, dy = x2 - x1, y2 - y1
        l2 = dx * dx + dy * dy
        best, idx = eps, -1
        for i in range(s + 1, e):
            px, py = pts[i]
            t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2)) if l2 else 0.0
            d = math.hypot(px - x1 - t * dx, py - y1 - t * dy)
            if d > best:
                best, idx = d, i
        if idx >= 0:
            keep.add(idx)
            stack += [(s, idx), (idx, e)]
    return [pts[i] for i in sorted(keep)]


def area(r):
    x0, y0 = r[0]
    return sum((a[0] - x0) * (b[1] - y0) - (b[0] - x0) * (a[1] - y0) for a, b in zip(r, r[1:])) / 2


def polys(geom):
    if geom["type"] == "Polygon":
        return [geom["arcs"]]
    return geom["arcs"] if geom["type"] == "MultiPolygon" else []


class Topo:
    def __init__(self, topo):
        (sx, sy), (tx, ty) = topo["transform"]["scale"], topo["transform"]["translate"]
        self.arcs = []
        for arc in topo["arcs"]:
            x = y = 0
            pts = []
            for dx, dy in arc:
                x, y = x + dx, y + dy
                pts.append((x * sx + tx, y * sy + ty))
            self.arcs.append(pts)
        self.cache = {}

    def arc(self, i, eps):
        k = i if i >= 0 else ~i
        if (k, eps) not in self.cache:
            self.cache[k, eps] = [(round(x, 4), round(y, 4)) for x, y in dp(self.arcs[k], eps)]
        pts = self.cache[k, eps]
        return pts if i >= 0 else pts[::-1]

    def ring(self, idxs, eps_of):
        """Assemble a ring; single-arc islands that collapse are retried at finer tolerance."""
        for f in (1, 0.5, 0.25, 0.1, 0):
            out = []
            for i in idxs:
                for p in self.arc(i, eps_of(i if i >= 0 else ~i) * f):
                    if not out or out[-1] != p:
                        out.append(p)
            if len(out) >= 4 and (len(out) >= 6 or f == 0 or len(idxs) > 1) and abs(area(out)) > 0:
                return out
            if len(idxs) > 1:  # finer arcs would no longer match the neighbours
                break
        return out if len(out) >= 4 and abs(area(out)) > 0 else None


def build_polys(topo, geom, eps_of, min_area=0.0):
    res = []
    for rings in polys(geom):
        outer = topo.ring(rings[0], eps_of)
        if not outer:
            continue
        rs = [outer] + [h for h in (topo.ring(r, eps_of) for r in rings[1:]) if h]
        res.append((abs(area(outer)), [[list(p) for p in r] for r in rs]))
    res.sort(key=lambda t: -t[0])
    return [r for i, (a, r) in enumerate(res) if i == 0 or a >= min_area]


def dump(path, feats):
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False,
                               separators=(",", ":")), encoding="utf-8")


def main():
    if not RAW.exists():
        import httpx
        RAW.parent.mkdir(parents=True, exist_ok=True)
        r = httpx.get(RAW_URL, headers={"User-Agent": "TaiwanMapBuilder/1.0"}, follow_redirects=True, timeout=60)
        r.raise_for_status()
        RAW.write_bytes(r.content)
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    topo = Topo(raw)
    MUNI.mkdir(parents=True, exist_ok=True)
    towns = raw["objects"]["towns"]["geometries"]

    # An arc takes the finest tolerance of the counties using it, so county borders agree across files.
    arc_eps = {}
    for g in towns:
        eps = EPS_FINE if CODE[tai(g["properties"]["COUNTYNAME"])] in FINE else EPS_MUNI
        for poly in polys(g):
            for r in poly:
                for i in r:
                    k = i if i >= 0 else ~i
                    arc_eps[k] = min(eps, arc_eps.get(k, eps))

    by = defaultdict(list)
    for g in towns:
        p = g["properties"]
        county = tai(p["COUNTYNAME"])
        ps = build_polys(topo, g, arc_eps.__getitem__)
        assert ps, p
        by[CODE[county]].append({
            "type": "Feature",
            "properties": {"prefCode": CODE[county], "muniCode": p["TOWNCODE"], "N03_003": county,
                           "N03_004": tai(p["TOWNNAME"])},
            "geometry": {"type": "Polygon", "coordinates": ps[0]} if len(ps) == 1
            else {"type": "MultiPolygon", "coordinates": ps}})
    for code, feats in sorted(by.items()):
        feats.sort(key=lambda f: f["properties"]["muniCode"])
        dump(MUNI / f"{code}.geojson", feats)

    light = []
    for g in raw["objects"]["counties"]["geometries"]:
        ps = build_polys(topo, g, lambda k: EPS_LIGHT, MIN_AREA_LIGHT)
        light.append({"type": "Feature", "properties": {"code": CODE[tai(g["properties"]["COUNTYNAME"])]},
                      "geometry": {"type": "MultiPolygon", "coordinates": ps}})
    light.sort(key=lambda f: f["properties"]["code"])
    dump(DATA / "prefectures_light.geojson", light)
    print(f"{sum(map(len, by.values()))} towns in {len(by)} files, {len(light)} counties")


if __name__ == "__main__":
    main()
