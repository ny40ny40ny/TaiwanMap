# TaiwanMap data contracts

TaiwanMap is a Taiwan edition of F:\JapanMap (read-only reference, never modify it). Same app, Taiwan data.
All facts, coordinates and routes come from real sources you look up (Wikipedia/Wikidata/Commons API, OpenStreetMap, 政府開放資料, official sites), never from memory alone.

## County codes (`prefCode`) and regions (`regionKey`)
north 北部: 01 臺北市, 02 新北市, 03 基隆市, 04 桃園市, 05 新竹市, 06 新竹縣, 07 宜蘭縣
central 中部: 08 苗栗縣, 09 臺中市, 10 彰化縣, 11 南投縣, 12 雲林縣
south 南部: 13 嘉義市, 14 嘉義縣, 15 臺南市, 16 高雄市, 17 屏東縣
east 東部: 18 花蓮縣, 19 臺東縣
islands 離島: 20 澎湖縣, 21 金門縣, 22 連江縣
Use 臺 (not 台) in county/town names; Traditional Chinese with Taiwan usage everywhere in zh text.

## scripts/attractions/<batch>.json  (UTF-8 array)
{ "id": "taipei-101",                 // kebab-case ASCII, unique, prefixed by county or place
  "prefCode": "01", "municipalityName": "信義區",   // official 鄉鎮市區 name; its code is assigned later by point-in-polygon and must agree with lat/lon
  "category": one of 歷史文化|自然風景|城市地標|溫泉療癒|美食街區|海島秘境|主題樂園,
  "wikiTitle": "台北101",             // exact zh.wikipedia article title ("" if none)
  "wikidata": "Q83101",               // "" if none
  "commonsCategory": "Taipei 101",    // Commons category without prefix, "" if none
  "commonsQuery": "Taipei 101 skyline", // short fallback Commons search
  "lat": 25.0339, "lon": 121.5645,    // WGS84 from Wikipedia/Wikidata/OSM, not memory
  "name": "...", "nameEn": "...", "nameJa": "...",
  "zh": {"tagline","description","highlights":[3],"access","bestSeason","hours"},
  "en": {"municipalityName","tagline","description","highlights":[3],"access","bestSeason","hours"},
  "ja": {same keys as en} }
description: two paragraphs joined by \n\n (zh ~120-180 chars total; en/ja equivalent). Write original prose, do not copy sources.
hours/access: state only what a source supports; if opening hours are not confirmed write 依官方公告 (en "Check official notice", ja "公式案内をご確認ください"). Skip places that are permanently closed; if long-term closed or damaged (e.g. Taroko after the 2024 quake) say so accurately.

## data/rail_lines.json, rail_stations.json, rail_train_types.json
Same structure as JapanMap (see F:\JapanMap\data and F:\JapanMap\scripts\build_rail_data.py), except:
cat: hsr 高鐵 | tra 台鐵 | metro 捷運 | lrt 輕軌 | forest 林鐵・糖鐵 | cable 纜車
rc: "11" 高速鐵路, "12" 普通鐵路, "13" 纜車, "14" 高運量捷運, "15" 中運量捷運, "21" 輕軌, "22" 窄軌鐵路
regs: regionKey values above. col: the official line colour.
`stns` must be in true running order. Station names in Traditional Chinese without the 站 suffix (keep it in 台北車站).
One station entry per physical interchange (lines listed together) where the operators' stations share a name and are adjacent.
