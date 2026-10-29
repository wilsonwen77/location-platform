#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""臺北市防空避難設備 CSV → GeoJSON（WGS84）。
用法：python -I scripts/shelters_csv_to_geojson.py <來源.csv> <輸出.geojson>
來源欄位：項次,行政區,分局,名稱,里別,地址,地下層數位址,容納人數,座標X(經度),座標Y(緯度),場所名稱
"""
import csv, json, sys


def main() -> int:
    if len(sys.argv) != 3:
        print("用法：python -I scripts/shelters_csv_to_geojson.py <來源.csv> <輸出.geojson>", file=sys.stderr)
        return 2
    src, out = sys.argv[1], sys.argv[2]
    feats, skipped = [], 0
    with open(src, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                lng = float(row["座標X"]); lat = float(row["座標Y"])
            except (ValueError, KeyError, TypeError):
                skipped += 1; continue
            if not (119.0 <= lng <= 122.5 and 21.5 <= lat <= 25.5):  # 台灣範圍健檢
                skipped += 1; continue
            cap = (row.get("容納人數") or "").strip()
            try:
                cap = int(float(cap))
            except (ValueError, TypeError):
                cap = None
            feats.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [round(lng, 6), round(lat, 6)]},
                "properties": {
                    "kind": "air_raid",
                    "name": (row.get("場所名稱") or "").strip(),
                    "type": (row.get("名稱") or "").strip(),
                    "district": (row.get("行政區") or "").strip(),
                    "address": (row.get("地址") or "").strip(),
                    "capacity": cap,
                },
            })
    fc = {
        "type": "FeatureCollection",
        "metadata": {
            "source": "臺北市政府警察局 北市警政APP_防空避難設備位置 (data.taipei, OD)",
            "license": "政府資料開放授權 Open Data",
            "crs": "WGS84", "count": len(feats),
        },
        "features": feats,
    }
    with open(out, "w", encoding="utf-8") as f:
        json.dump(fc, f, ensure_ascii=False)
    print(f"features: {len(feats)} | skipped: {skipped} | -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
