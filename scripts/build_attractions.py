"""Merge scripts/attractions/*.json into data/attractions.json and data/i18n_{en,ja}.json, and check the data."""
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
IMG_DIR = ROOT / "assets" / "images"
CATEGORIES = {"歷史文化", "自然風景", "城市地標", "溫泉療癒", "美食街區", "海島秘境", "主題樂園"}
TOP = ("id", "prefCode", "municipalityName", "category", "lat", "lon", "name", "nameEn", "nameJa", "zh", "en", "ja")
TEXT = ("tagline", "description", "highlights", "access", "bestSeason", "hours")
# Characters that exist only in simplified Chinese (or are wrong in Taiwan usage); shared variants such as 台, 里, 后 are left out.
SIMPLIFIED = set("国东车门马鸟鱼龙风飞见观览览贝页长开关闭问间闻阳阴陆陈际险难云电乐乡书买卖卫厂厅历压参双发变叶号"
                 "吗听启员响园围图圆圣场坏块坚坛坝垒处备复头夹夺奖妇妈孙学宁宝实审宽宾对寻导寿将尔尘尝层属岁岛岭岗峡币帅师帐带帮"
                 "广庄庆库应庙废异弃张弥弯弹强归录彻忆怀态总恋恒恶惊惯愿懒戏战户扑执扩扫扬扰抚护报拥择挂挡挤挥损换据"
                 "摄摆敌数断无旧时显晒晓晕暂术杀杂权条来杨极构枪柜标栈树样桥检楼横欢欧残毁气汇汉汤沟没沪泪泽洁浅测济浓"
                 "涛涝润涨渐温湾湿满滨滩灭灯灵灾炉点炼烂热爱牵犹状独狭狮猎猫献环现疗痒盐监盖盘矿码砖确础离种积称穷窑竞笔"
                 "笼筑筛签简类粮紧红约级纪纯纱纲纳纵纷纸纹纺线练组细织终绍经结绕绘给络绝统继绩绪续维绵综绿缆缓编缘缩罗罚聪职联肃"
                 "肠肤胜脉脏脑脚脸艺节苏苹茎荐荣药莲获营萧萨蓝虽虾蚀蛮补装见规视觉触誉计订认讨让训议记讲许论设访证评识诉词试诗诚话"
                 "询该详语误说请诸读课谁调谈谊谢谱贝负贡财责贤败货质贩贫购贯贵贸费贺资赏赐赛赞赠赶趋跃践踪车轨转轮软轻载较辆辉输"
                 "达迁过运还这进远连迟适选递逻遗邮邻郑酿释里鉴针钓钟钢钱铁铃银铜铺链销锁锅错锦键镇镜闪闲间闽阅阔队阶随隐雾静韩页顶"
                 "项顺须顾预领颇频题颜额风飘饭饮饰饼馆馈驰驱驻驾骑验鲁鲜鸡鸣鸭鸿鹅鹤鹰麦黄齐齿龟") - set("里黄恒冲庄干才台")
problems = []


def err(aid, msg):
    problems.append(f"{aid}: {msg}")


def rings(geom):
    return [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]


def in_ring(x, y, ring):
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def contains(geom, x, y):
    return any(in_ring(x, y, p[0]) and not any(in_ring(x, y, h) for h in p[1:]) for p in rings(geom))


def distance_km(geom, x, y):
    kx, ky, best = 111.32 * math.cos(math.radians(y)), 110.6, 1e9
    for poly in rings(geom):
        for ring in poly:
            for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
                ax, ay, bx, by = (x1 - x) * kx, (y1 - y) * ky, (x2 - x) * kx, (y2 - y) * ky
                dx, dy = bx - ax, by - ay
                t = max(0, min(1, -(ax * dx + ay * dy) / ((dx * dx + dy * dy) or 1)))
                best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return best


_muni = {}


def towns(pref):
    """[(code, name, geometry)] of one county."""
    if pref not in _muni:
        p = DATA / "muni" / f"{pref}.geojson"
        try:
            feats = json.loads(p.read_text(encoding="utf-8"))["features"]
        except (OSError, ValueError):
            feats = []
        _muni[pref] = [(f["properties"]["muniCode"], f["properties"].get("N03_004") or f["properties"].get("N03_003"),
                        f["geometry"]) for f in feats]
    return _muni[pref]


def muni_code(a):
    aid, x, y, want = a["id"], a["lon"], a["lat"], a["municipalityName"]
    ts = towns(a["prefCode"])
    if not ts:
        err(aid, f"no data/muni/{a['prefCode']}.geojson yet")
        return ""
    named = next((t for t in ts if t[1] == want), None)
    if not named:
        err(aid, f"municipalityName {want} is not a town of county {a['prefCode']}")
    hit = next((t for t in ts if contains(t[2], x, y)), None)
    if hit:
        if hit[1] == want:
            return hit[0]
        d = distance_km(named[2], x, y) if named else 999
        if d <= 0.4:  # simplified borders: trust the named town
            return named[0]
        err(aid, f"({y},{x}) lies in {hit[1]}, but municipalityName is {want} ({d:.1f} km away)")
        return hit[0]
    if named:
        d = distance_km(named[2], x, y)
        if d > 1.5:
            err(aid, f"({y},{x}) is outside county {a['prefCode']}, {d:.1f} km from {want}")
        return named[0]
    return ""


def load():
    items, seen = [], {}
    for f in sorted((ROOT / "scripts" / "attractions").glob("*.json")):
        try:
            batch = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            err(f.name, f"does not parse, skipped ({e})")
            continue
        for a in batch:
            aid = a.get("id") or f"{f.name}:{a.get('name')}"
            missing = [k for k in TOP if a.get(k) in (None, "", {})]
            for lang in ("zh", "en", "ja"):
                sec = a.get(lang) or {}
                missing += [f"{lang}.{k}" for k in TEXT + (() if lang == "zh" else ("municipalityName",)) if not sec.get(k)]
            if missing:
                err(aid, f"missing {', '.join(missing)}")
                if set(missing) & set(TOP):
                    continue
            if aid in seen:
                err(aid, f"duplicate id in {seen[aid]} and {f.name}, second one dropped")
                continue
            seen[aid] = f.name
            if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", aid):
                err(aid, "id is not kebab-case ASCII")
            if a["category"] not in CATEGORIES:
                err(aid, f"bad category {a['category']}")
            for lang in ("zh", "en", "ja"):
                if len(a[lang].get("highlights") or []) != 3:
                    err(aid, f"{lang}.highlights does not have 3 entries")
                if "\n\n" not in (a[lang].get("description") or ""):
                    err(aid, f"{lang}.description is not two paragraphs")
            zh = a["name"] + a["municipalityName"] + json.dumps(a["zh"], ensure_ascii=False)
            bad = sorted(set(zh.replace("藍晒圖", "")) & SIMPLIFIED)
            if bad:
                err(aid, f"simplified-looking characters: {''.join(bad)}")
            kana = re.findall(r"[ぁ-ゖァ-ヺ]+", zh)
            if kana:
                err(aid, f"kana in Chinese text: {kana}")
            # access may quote a stop or bus number as printed on the sign, e.g. S15 (小15)
            english = {k: v for k, v in a["en"].items() if k != "access"}
            if re.search(r"[\u4e00-\u9fff]", json.dumps(english, ensure_ascii=False) + a["nameEn"]):
                err(aid, "Chinese characters in English text")
            items.append(a)
    names = {}
    for a in items:
        k = (a["prefCode"], a["name"])
        if k in names:
            err(a["id"], f"same name as {names[k]}")
        names[k] = a["id"]
        for b in items:
            if a["id"] < b["id"] and abs(a["lat"] - b["lat"]) < 5e-4 and abs(a["lon"] - b["lon"]) < 5e-4:
                err(a["id"], f"same position as {b['id']}")
    return sorted(items, key=lambda a: a["prefCode"])


def dump(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    items = load()
    out, i18n = [], {"en": {}, "ja": {}}
    for a in items:
        imgs = [f"/assets/images/{a['id']}_{n}.jpg" for n in range(4) if (IMG_DIR / f"{a['id']}_{n}.jpg").exists()]
        out.append({"id": a["id"], "prefCode": a["prefCode"], "municipalityCode": muni_code(a),
                    "municipalityName": a["municipalityName"], "name": a["name"], "nameEn": a["nameEn"],
                    "nameJa": a["nameJa"], "category": a["category"], **{k: a["zh"].get(k, "") for k in TEXT},
                    "images": imgs, "lat": a["lat"], "lon": a["lon"]})
        for lang, name in (("en", a["nameEn"]), ("ja", a["nameJa"])):
            s = a[lang]
            i18n[lang][a["id"]] = {"name": name, "municipalityName": s.get("municipalityName", ""),
                                   **{k: s.get(k, "") for k in TEXT}}
    prefs = {}
    try:
        prefs = json.loads((DATA / "i18n_prefs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        err("i18n_prefs.json", f"not usable: {e}")
    dump("attractions.json", out)
    for lang in ("en", "ja"):
        if prefs and lang not in prefs:
            err("i18n_prefs.json", f"has no '{lang}' key (keys: {list(prefs)[:5]})")
        dump(f"i18n_{lang}.json", {"prefectures": prefs.get(lang, {}), "attractions": i18n[lang]})
    counts = {}
    for a in out:
        counts[a["prefCode"]] = counts.get(a["prefCode"], 0) + 1
    print(f"{len(out)} attractions, {sum(len(a['images']) for a in out)} pictures; per county: {counts}")
    print("fewer than 4 pictures:", {a["id"]: len(a["images"]) for a in out if len(a["images"]) < 4})
    for p in problems:
        print("ERROR", p)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
