// 使用 OpenStreetMap Overpass API 拉台灣的醫療 + 避難資源、存成 JSON。
// 用法：node scripts/fetch-overpass-resources.mjs
// 輸出：public/opendata/osm-medical.json + public/opendata/osm-shelter.json
//
// Overpass 公益端點輪詢順序：overpass.de → overpass.kumi.systems → overpass.osm.ch
// 查詢範圍：台灣全島 + 離島（ISO3166-1 "TW"）
// amenity 類型：
//   醫療: hospital, clinic, pharmacy, doctors
//   避難: shelter, emergency_point（emergency=assembly_point）

import { writeFile, mkdir } from "node:fs/promises";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const OUT_MED = `${__dirname}/../public/opendata/osm-medical.json`;
const OUT_SHEL = `${__dirname}/../public/opendata/osm-shelter.json`;

const ENDPOINTS = [
  "https://overpass-api.de/api/interpreter",
  "https://overpass.kumi.systems/api/interpreter",
  "https://overpass.osm.ch/api/interpreter",
];

const QUERY_MEDICAL = `
[out:json][timeout:120];
area["ISO3166-1"="TW"]->.tw;
(
  node["amenity"~"^(hospital|clinic|pharmacy|doctors)$"](area.tw);
  way["amenity"~"^(hospital|clinic|pharmacy|doctors)$"](area.tw);
  relation["amenity"~"^(hospital|clinic|pharmacy|doctors)$"](area.tw);
);
out center tags;
`;

const QUERY_SHELTER = `
[out:json][timeout:120];
area["ISO3166-1"="TW"]->.tw;
(
  node["amenity"="shelter"](area.tw);
  way["amenity"="shelter"](area.tw);
  node["emergency"="assembly_point"](area.tw);
  way["emergency"="assembly_point"](area.tw);
);
out center tags;
`;

async function fetchOverpass(query) {
  for (const ep of ENDPOINTS) {
    try {
      console.log(`[overpass] trying ${ep}`);
      const r = await fetch(ep, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: `data=${encodeURIComponent(query)}`,
      });
      if (!r.ok) { console.log(`  ↳ HTTP ${r.status}, next`); continue; }
      const data = await r.json();
      return data;
    } catch (e) {
      console.log(`  ↳ ${e.message}, next`);
    }
  }
  throw new Error("all overpass endpoints failed");
}

function normalize(data, categoryLabel) {
  const out = [];
  for (const el of data.elements ?? []) {
    const lat = el.lat ?? el.center?.lat;
    const lon = el.lon ?? el.center?.lon;
    if (typeof lat !== "number" || typeof lon !== "number") continue;
    const tags = el.tags ?? {};
    const name = tags["name:zh-Hant"] || tags["name:zh"] || tags.name || tags["name:en"];
    if (!name) continue;
    out.push({
      id: `osm-${el.type}-${el.id}`,
      osmType: el.type,
      osmId: el.id,
      name,
      nameEn: tags["name:en"] ?? null,
      lat,
      lon,
      amenity: tags.amenity ?? null,
      emergency: tags.emergency ?? null,
      address: [tags["addr:city"], tags["addr:district"], tags["addr:street"], tags["addr:housenumber"]].filter(Boolean).join(""),
      city: tags["addr:city"] ?? null,
      district: tags["addr:district"] ?? null,
      phone: tags.phone ?? tags["contact:phone"] ?? null,
      website: tags.website ?? tags["contact:website"] ?? null,
      categoryLabel,
    });
  }
  return out;
}

async function main() {
  await mkdir(dirname(OUT_MED), { recursive: true });

  console.log("[medical] fetching…");
  const med = await fetchOverpass(QUERY_MEDICAL);
  const medList = normalize(med, "medical");
  await writeFile(OUT_MED, JSON.stringify(medList, null, 0));
  console.log(`[medical] wrote ${medList.length} items → ${OUT_MED}`);

  console.log("[shelter] fetching…");
  const shel = await fetchOverpass(QUERY_SHELTER);
  const shelList = normalize(shel, "shelter");
  await writeFile(OUT_SHEL, JSON.stringify(shelList, null, 0));
  console.log(`[shelter] wrote ${shelList.length} items → ${OUT_SHEL}`);
}

main().catch((e) => { console.error(e); process.exit(1); });
