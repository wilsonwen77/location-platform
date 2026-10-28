#!/usr/bin/env bash
# 建置台灣（含外島）自架向量底圖 PMTiles。
# 無需 Java：用 go-pmtiles 從 Protomaps 公開全球 build（OSM/ODbL）range 抽取台灣範圍。
# 產出：apps/web-console/public/basemap/taiwan.pmtiles（開發供應；正式可推 Cloudflare R2+CDN）。
# 排程：每 3 天跑一次即可更新（cron / 工作排程器）。來源 ODbL，需保留 © OpenStreetMap 標註。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT_DIR="$ROOT/apps/web-console/public/basemap"
OUT="$OUT_DIR/taiwan.pmtiles"
TOOLS="$ROOT/scripts/.tools"
EXE="$TOOLS/pmtiles.exe"
BBOX="118.0,21.5,122.5,26.5"   # 本島＋澎湖＋金門＋馬祖（南沙太平島另案）
GOPM_VER="1.31.2"

mkdir -p "$OUT_DIR" "$TOOLS"

# 1) 取得 go-pmtiles 工具
if [ ! -f "$EXE" ]; then
  echo "[*] 下載 go-pmtiles $GOPM_VER ..."
  curl -sL -o "$TOOLS/gopm.zip" \
    "https://github.com/protomaps/go-pmtiles/releases/download/v${GOPM_VER}/go-pmtiles_${GOPM_VER}_Windows_x86_64.zip"
  (cd "$TOOLS" && (unzip -o gopm.zip >/dev/null 2>&1 || powershell -Command "Expand-Archive -Force gopm.zip ."))
fi

# 2) 找最新可用的 Protomaps build（往回找 14 天）
BASE=""
for i in $(seq 0 14); do
  d=$(date -d "-$i day" +%Y%m%d 2>/dev/null || date -v-"$i"d +%Y%m%d)
  code=$(curl -s -r 0-10 -o /dev/null -w "%{http_code}" "https://build.protomaps.com/$d.pmtiles" || true)
  if [ "$code" = "206" ] || [ "$code" = "200" ]; then BASE="https://build.protomaps.com/$d.pmtiles"; echo "[*] 用 build $d"; break; fi
done
[ -n "$BASE" ] || { echo "找不到可用的 Protomaps build"; exit 1; }

# 3) 抽取台灣範圍
echo "[*] 抽取台灣範圍 → $OUT"
"$EXE" extract "$BASE" "$OUT" --bbox="$BBOX"
ls -lh "$OUT"
echo "[OK] 台灣底圖已更新。前端 /basemap/taiwan.pmtiles 即生效。"
