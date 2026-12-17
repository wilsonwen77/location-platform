// Nominatim geocode 新北市避難收容處所（data.ntpc.gov.tw 595 筆、無座標）→ 產出 geojson
// Nominatim rate limit：1 req/s，實測 1.2s/req 較安全
// 輸出：public/data/ntpc-shelters.geojson
//
// 用法：node scripts/geocode-ntpc-shelters-nominatim.mjs /tmp/ntpc-shelter.csv

import { readFile, writeFile, mkdir } from "node:fs/promises";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const OUT = `${__dirname}/../public/data/ntpc-shelters.geojson`;
const CSV = process.argv[2] ?? "/tmp/ntpc-shelter.csv";

const NOMINATIM = "https://nominatim.openstreetmap.org/search";
const UA = "lc1-showcase/0.1 (public-good location platform; wilson contact available)";

function parseCsvLine(line) {
  // 簡單 CSV parser、新北資料字段內無 quote、逗號為分隔
  return line.split(",");
}

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

async function geocode(query) {
  const url = `${NOMINATIM}?format=json&q=${encodeURIComponent(query)}&countrycodes=tw&limit=1`;
  const r = await fetch(url, { headers: { "User-Agent": UA, "Accept": "application/json" } });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  const arr = await r.json();
  if (!Array.isArray(arr) || arr.length === 0) return null;
  return { lat: parseFloat(arr[0].lat), lon: parseFloat(arr[0].lon) };
}

async function main() {
  console.log(`[geocode-ntpc] reading ${CSV}`);
  const text = await readFile(CSV, "utf8");
  const clean = text.replace(/^﻿/, "").replace(/\r/g, "");
  const lines = clean.split("\n").filter((l) => l.trim());
  const headers = parseCsvLine(lines[0]);
  const idx = (k) => headers.indexOf(k);
  const iName = idx("name");
  const iDistrict = idx("district");
  const iAddress = idx("address");
  const iPerson = idx("person");
  const iFlood = idx("suit_for_flood");
  const iQuake = idx("suit_for_earthquake");
  const iTsunami = idx("suit_for_tsunami");
  const iMudflow = idx("suit_for_mudflow");

  const features = [];
  let ok = 0, fail = 0;
  for (let i = 1; i < lines.length; i++) {
    const row = parseCsvLine(lines[i]);
    const name = row[iName]?.trim();
    const addr = row[iAddress]?.trim();
    if (!name || !addr) continue;
    const q = addr.replace(/[~\d\-號樓至]+樓?$/, "").trim();  // 去末尾的「x樓」
    let coord;
    try {
      coord = await geocode(q);
      if (!coord) coord = await geocode(addr);  // retry with full
    } catch (e) {
      console.log(`[${i}/${lines.length - 1}] ✗ ${name}: ${e.message}`);
    }
    if (!coord) {
      fail++;
      process.stdout.write(`[${i}/${lines.length - 1}] ✗ ${name}\n`);
    } else {
      ok++;
      const hazards = [];
      if (row[iFlood] === "是") hazards.push("水災");
      if (row[iMudflow] === "是") hazards.push("土石流");
      if (row[iQuake] === "是") hazards.push("震災");
      if (row[iTsunami] === "是") hazards.push("海嘯");
      features.push({
        type: "Feature",
        geometry: { type: "Point", coordinates: [coord.lon, coord.lat] },
        properties: {
          kind: "evacuation",
          name,
          type: "避難收容處所",
          district: row[iDistrict]?.trim(),
          address: addr,
          capacity: parseInt(row[iPerson]) || null,
          hazards,
        },
      });
      process.stdout.write(`[${i}/${lines.length - 1}] ✓ ${name} (${coord.lat.toFixed(4)},${coord.lon.toFixed(4)})\n`);
    }
    await sleep(1200);  // Nominatim 速率限制
    // 每 20 筆存一次 partial、crash recovery
    if (i % 20 === 0) {
      await mkdir(dirname(OUT), { recursive: true });
      await writeFile(OUT, JSON.stringify({
        type: "FeatureCollection",
        metadata: { source: "data.ntpc.gov.tw 新北市避難收容處所（Nominatim geocoded）", license: "政府資料開放授權 + OSM ODbL", count: features.length, partial: true, progress: `${i}/${lines.length - 1}` },
        features,
      }));
    }
  }

  await mkdir(dirname(OUT), { recursive: true });
  await writeFile(OUT, JSON.stringify({
    type: "FeatureCollection",
    metadata: { source: "data.ntpc.gov.tw 新北市避難收容處所（Nominatim geocoded）", license: "政府資料開放授權 + OSM ODbL", count: features.length, ok, fail },
    features,
  }));
  console.log(`[geocode-ntpc] DONE ok=${ok} fail=${fail} → ${OUT}`);
}

main().catch((e) => { console.error(e); process.exit(1); });
