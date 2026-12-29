# 台灣旅圖（TaiwanMap · Taiwan Interactive Atlas）

可互動式台灣 22 縣市與 368 鄉鎮市區旅遊地圖，提供 **Windows 離線桌面版** 與 **GitHub Pages 網頁版**。

## 功能特色
- **硬體加速 HTML5 Canvas `Path2D` 地圖引擎**：流暢縮放與拖曳。
- **三層式探索體驗**：點選縣市平滑放大 → 點選鄉鎮市區顯示景點字卡 → 點選字卡進入完整景點說明頁、實用資訊與多圖燈箱相簿。
- **五大地區篩選**：北部、中部、南部、東部、離島。
- **鐵路模式**：高鐵、台鐵、捷運、輕軌、林鐵・糖鐵與纜車的路線、車站、轉乘與路線規劃（不含時刻與票價）。
- **三種語言**：繁體中文、English、日本語。
- **三組字體即時切換**：旅誌明朝（思源宋體＋霞鶩文楷）、溫潤文楷、圓體。
- **個人收藏與自訂景點**：支援收藏景點、建立景點群組、為任一鄉鎮市區新增自訂景點與相片。

## 本機開發與打包（Windows 桌面版）
```powershell
pip install -r requirements.txt
python main.py          # 直接執行桌面版
python build_exe.py     # 重新打包獨立執行檔至 dist/
```

## 更新 GitHub Pages 網頁版
```powershell
python scripts/build_web.py
```
執行後將 `docs/` 推送至 GitHub，並在 Repository 的 **Settings → Pages** 選擇 `main` / `/docs` 即可發布。

## 資料來源
- 縣市與鄉鎮市區界線：內政部國土測繪中心，經 [taiwan-atlas](https://www.npmjs.com/package/taiwan-atlas) 整理。
- 鐵路路線與車站：© [OpenStreetMap](https://www.openstreetmap.org/copyright) 貢獻者（ODbL）。
- 景點座標與相片：維基百科、Wikidata 與 Wikimedia Commons，相片著作權屬各原作者，依其授權條款使用。
