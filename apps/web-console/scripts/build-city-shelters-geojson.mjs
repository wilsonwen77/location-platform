#!/usr/bin/env node
// 通用腳本：各縣市 opendata 避難所 CSV → geojson（有經緯度就不 geocode）
// 使用：node build-city-shelters-geojson.mjs <csv-path> <city-name> <output-geojson-path>
//
// CSV 欄位假設（桃園市政府 opendata 格式；其他市可能要加 schema）：
//   建築物名稱 / 轄管分局 / 地址_路 ... 地址_樓 / 可容納人數 / 緯度 / 經度
//
// 2026-12-17 Wilson: 把 Taiwan 避難資源湊齊

import { readFileSync, writeFileSync } from "node:fs";

function parseCsv(text) {
  // 簡易 CSV parser（支援 quoted field + comma inside quote）
  const rows = [];
  let row = [], field = "", inQ = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (inQ) {
      if (c === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (c === '"') { inQ = false; }
      else { field += c; }
    } else {
      if (c === '"') { inQ = true; }
      else if (c === ",") { row.push(field); field = ""; }
      else if (c === "\n") { row.push(field); rows.push(row); row = []; field = ""; }
      else if (c === "\r") { /* skip */ }
      else { field += c; }
    }
  }
  if (field.length || row.length) { row.push(field); rows.push(row); }
  return rows;
}

function clean(v) { return v && v !== "N/A" ? v.trim() : ""; }

function composeAddress(r, city) {
  const parts = [
    city,
    r["里別"],
    r["地址_路"] || r["地址_街"] || r["地址_非路"],
    r["地址_段"] && `${r["地址_段"]}段`,
    r["地址_巷"] && `${r["地址_巷"]}巷`,
    r["地址_弄"] && `${r["地址_弄"]}弄`,
    r["地址_號"] && `${r["地址_號"]}號`,
    r["地址_之號"] && `之${r["地址_之號"]}`,
    r["地址_樓"] && `${r["地址_樓"]}樓`,
  ].map(clean).filter(Boolean);
  return parts.join("");
}

function main() {
  const [csvPath, cityName, outPath] = process.argv.slice(2);
  if (!csvPath || !cityName || !outPath) {
    console.error("usage: node build-city-shelters-geojson.mjs <csv> <city> <out>");
    process.exit(1);
  }
  const raw = readFileSync(csvPath, "utf8").replace(/^﻿/, "");
  const rows = parseCsv(raw);
  const header = rows[0];
  console.log(`[csv] header ${header.length} cols, body ${rows.length - 1} rows`);

  const latIdx = header.findIndex((h) => h.includes("緯度"));
  const lngIdx = header.findIndex((h) => h.includes("經度"));
  if (latIdx < 0 || lngIdx < 0) {
    console.error("[csv] missing 緯度/經度 column");
    process.exit(2);
  }

  const features = [];
  let skipped = 0;
  for (let i = 1; i < rows.length; i++) {
    const cells = rows[i];
    const rec = {};
    header.forEach((h, j) => { rec[h] = cells[j] ?? ""; });
    const lat = parseFloat(rec[header[latIdx]]);
    const lng = parseFloat(rec[header[lngIdx]]);
    if (!isFinite(lat) || !isFinite(lng) || lat === 0 || lng === 0) { skipped++; continue; }
    // 粗略範圍檢查：台灣 lat 21-26, lng 118-123
    if (lat < 21 || lat > 26 || lng < 118 || lng > 123) { skipped++; continue; }
    const district = (rec["轄管分局"] || "").replace(/分局$/, "區");
    features.push({
      type: "Feature",
      geometry: { type: "Point", coordinates: [lng, lat] },
      properties: {
        kind: "air_raid",
        name: rec["建築物名稱"] || "(未命名)",
        type: "防空疏散避難設施",
        district: district || "其他區",
        address: composeAddress(rec, cityName),
        capacity: parseInt(rec["可容納人數"], 10) || undefined,
        undergroundFloors: rec["地下樓層數"] || undefined,
      },
    });
  }
  const out = { type: "FeatureCollection", meta: { city: cityName, source: `${cityName}政府 opendata`, built: new Date().toISOString(), count: features.length }, features };
  writeFileSync(outPath, JSON.stringify(out));
  console.log(`[out] ${features.length} features, ${skipped} skipped → ${outPath}`);
}

main();
