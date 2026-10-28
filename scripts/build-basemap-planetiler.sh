#!/usr/bin/env bash
# 主權底圖建置：planetiler 從「原始 OSM 開放資料」自建台灣向量底圖（OpenMapTiles schema）。
# 完全不依賴外部圖磚/build 伺服器＝最高自主、可離線/air-gapped。來源 ODbL/CC-BY，需保留標註。
# 註：本機沙箱擋 Java 網路下載器，故採「先 curl 下載來源 → planetiler 離線處理」。
# 排程：每 3 天重跑即更新（cron / 工作排程器）。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TOOLS="$ROOT/scripts/.tools"
SRC="$TOOLS/data/sources"
OUT="$ROOT/apps/web-console/public/basemap/taiwan.pmtiles"
JDK_VER="21"
PLANETILER_VER="latest"
# 烘入的地名語言（可調；對齊規格 18 的 5 語＋中文變體）
LANGS="name:en,name:zh,name:zh-Hant,name:ja,name:th,name:vi"
mkdir -p "$SRC" "$(dirname "$OUT")"

# 1) 可攜 JDK
if [ ! -x "$TOOLS"/jdk-*/bin/java.exe ] 2>/dev/null; then
  echo "[*] 下載可攜 JDK21..."; curl -sL -o "$TOOLS/jdk.zip" "https://aka.ms/download-jdk/microsoft-jdk-${JDK_VER}-windows-x64.zip"
  (cd "$TOOLS" && (unzip -oq jdk.zip || powershell -Command "Expand-Archive -Force jdk.zip ."))
fi
JAVA=$(ls "$TOOLS"/jdk-*/bin/java.exe | head -1)

# 2) planetiler
[ -f "$TOOLS/planetiler.jar" ] || { echo "[*] 下載 planetiler..."; curl -sL -o "$TOOLS/planetiler.jar" "https://github.com/onthegomap/planetiler/releases/${PLANETILER_VER}/download/planetiler.jar"; }

# 3) 來源（curl 下載；planetiler 離線用）
dl(){ [ -f "$SRC/$2" ] || { echo "[*] 下載 $2..."; curl -sL -o "$SRC/$2" "$1"; }; }
dl "https://download.geofabrik.de/asia/taiwan-latest.osm.pbf" "taiwan.osm.pbf"
dl "https://osmdata.openstreetmap.de/download/water-polygons-split-3857.zip" "water-polygons-split-3857.zip"
dl "https://naciscdn.org/naturalearth/packages/natural_earth_vector.sqlite.zip" "natural_earth_vector.sqlite.zip"
dl "https://github.com/lukasmartinelli/osm-lakelines/releases/download/v0.9/lake_centerline.shp.zip" "lake_centerline.shp.zip"

# 4) 離線建圖（--download=false 避開被擋的 Java 下載器）
echo "[*] planetiler 離線建圖 → $OUT"
"$JAVA" -Xmx6g -jar "$TOOLS/planetiler.jar" \
  --osm_path="$SRC/taiwan.osm.pbf" --download=false \
  --extra_name_tags="$LANGS" \
  --output="$OUT" --force
ls -lh "$OUT"
echo "[OK] 台灣主權底圖已建好。前端 /basemap/taiwan.pmtiles 即生效（OpenMapTiles schema）。"
