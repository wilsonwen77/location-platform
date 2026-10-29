#!/usr/bin/env bash
# 避難所真實資料每 3 天自動更新：從 data.taipei 下載最新「北市警政APP_防空避難設備位置」
# → 轉成 public/data/taipei-shelters.geojson（前端即生效，無需改碼）。
# 對齊底圖更新策略（build-basemap-*.sh）。排程見檔末說明。
# 來源授權：政府資料開放授權（Open Data）。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RID="39ca53a1-c861-40bc-b329-fc9b28c10e01"   # data.taipei 資源 ID（115年防空避難設備位置）
URL="https://data.taipei/api/frontstage/tpeod/dataset/resource.download?rid=${RID}"
OUT="$ROOT/apps/web-console/public/data/taipei-shelters.geojson"
TMP="$(mktemp -t shelters-XXXXXX.csv)"
trap 'rm -f "$TMP"' EXIT

echo "[*] 下載 data.taipei 防空避難 CSV ..."
curl -fsSL --max-time 60 -o "$TMP" "$URL"
bytes=$(wc -c < "$TMP")
if [ "$bytes" -lt 10000 ]; then
  echo "[!] 下載內容過小（${bytes} bytes），可能來源異常；保留舊檔不覆寫。" >&2
  exit 1
fi

echo "[*] 轉成 GeoJSON ..."
mkdir -p "$(dirname "$OUT")"
NEW="${OUT}.new"
python -I "$ROOT/scripts/shelters_csv_to_geojson.py" "$TMP" "$NEW"

# 健檢：至少數千筆才覆蓋（避免壞資料洗掉好資料）
cnt=$(python -I -c "import json,sys;print(len(json.load(open(sys.argv[1],encoding='utf-8'))['features']))" "$NEW")
if [ "$cnt" -lt 3000 ]; then
  echo "[!] 轉出筆數 ${cnt} 過少，疑似來源異常；保留舊檔不覆寫。" >&2
  rm -f "$NEW"; exit 1
fi
mv -f "$NEW" "$OUT"
echo "[OK] 已更新 $OUT（${cnt} 筆）。前端重新整理即生效。"

# ── 排程（每 3 天一次）──────────────────────────────────────────────
# Windows 工作排程器（PowerShell，於專案根目錄執行一次即註冊；路徑請依實機調整）：
#   schtasks /Create /SC DAILY /MO 3 /TN "loc-shelters-update" /ST 04:30 ^
#     /TR "C:\Program Files\Git\bin\bash.exe -lc 'cd /d/location/platform && scripts/update-shelters-taipei.sh'"
# Linux/cron（每 3 天 04:30）：
#   30 4 */3 * * cd /d/location/platform && scripts/update-shelters-taipei.sh >> /var/log/loc-shelters.log 2>&1
