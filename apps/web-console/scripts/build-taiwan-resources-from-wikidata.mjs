// 台灣醫療 + 避難資源抓取（公益、無 key）
// - 醫院：Wikidata SPARQL（CORS 友善、query.wikidata.org）
// - 避難所：OSM Overpass bbox 查詢（Wikidata 覆蓋率太低）
// 用法：node scripts/build-taiwan-resources-from-wikidata.mjs
// 輸出：public/opendata/wikidata-medical.json + public/opendata/osm-shelter.json
// 備註：另有 scripts/fetch-overpass-resources.mjs（舊的 ISO area 版本、常 rate limit）。

import { writeFile, mkdir } from "node:fs/promises";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const OUT_MED = `${__dirname}/../public/opendata/wikidata-medical.json`;
const OUT_SHEL = `${__dirname}/../public/opendata/wikidata-shelter.json`;

const SPARQL_ENDPOINT = "https://query.wikidata.org/sparql";

// OSM Overpass（避難所用、wikidata 覆蓋低）
const OSM_ENDPOINTS = [
  "https://overpass.kumi.systems/api/interpreter",
  "https://overpass-api.de/api/interpreter",
  "https://overpass.osm.ch/api/interpreter",
];
const BBOX_TW = "21.5,118.0,26.5,122.5";
const OSM_SHELTER_QUERY = `
[out:json][timeout:180];
(
  node["amenity"="shelter"](${BBOX_TW});
  way["amenity"="shelter"](${BBOX_TW});
  node["emergency"="assembly_point"](${BBOX_TW});
  way["emergency"="assembly_point"](${BBOX_TW});
  node["emergency"="shelter"](${BBOX_TW});
  way["emergency"="shelter"](${BBOX_TW});
);
out center tags;
`;
const OUT_OSM_SHEL = `${__dirname}/../public/opendata/osm-shelter.json`;

async function fetchOsmShelters() {
  for (const ep of OSM_ENDPOINTS) {
    try {
      console.log(`[osm-shelter] POST ${ep}`);
      const r = await fetch(ep, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded", "User-Agent": "lc1-showcase/0.1 (public-good)" },
        body: `data=${encodeURIComponent(OSM_SHELTER_QUERY)}`,
      });
      if (!r.ok) { console.log(`  ↳ HTTP ${r.status}, 等 3 秒試下一個`); await new Promise((x) => setTimeout(x, 3000)); continue; }
      return r.json();
    } catch (e) {
      console.log(`  ↳ ${e.message}, 等 3 秒試下一個`);
      await new Promise((x) => setTimeout(x, 3000));
    }
  }
  return { elements: [] };
}

function normalizeOsm(data) {
  const out = [];
  for (const el of data.elements ?? []) {
    const lat = el.lat ?? el.center?.lat;
    const lon = el.lon ?? el.center?.lon;
    if (typeof lat !== "number" || typeof lon !== "number") continue;
    const tags = el.tags ?? {};
    const name = tags["name:zh-Hant"] || tags["name:zh"] || tags.name || tags["name:en"] || `(未命名 #${el.id})`;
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
      shelterType: tags["shelter_type"] ?? null,
      address: [tags["addr:city"], tags["addr:district"], tags["addr:street"], tags["addr:housenumber"]].filter(Boolean).join(""),
      city: tags["addr:city"] ?? null,
      district: tags["addr:district"] ?? null,
      capacity: tags.capacity ? Number(tags.capacity) || null : null,
      categoryLabel: "shelter",
    });
  }
  return out;
}

const QUERY_MEDICAL = `
SELECT ?item ?itemLabel ?itemLabelEn ?coord ?cityLabel ?addrZh ?phone ?website ?wiki WHERE {
  {
    ?item wdt:P31/wdt:P279* wd:Q16917 .
  } UNION {
    ?item wdt:P31/wdt:P279* wd:Q4287745 .
  } UNION {
    ?item wdt:P31/wdt:P279* wd:Q540857 .
  }
  ?item wdt:P17 wd:Q865 .
  ?item wdt:P625 ?coord .
  OPTIONAL { ?item wdt:P131 ?city . }
  OPTIONAL { ?item wdt:P6375 ?addrZh . FILTER(LANG(?addrZh) = "zh-tw" || LANG(?addrZh) = "zh") }
  OPTIONAL { ?item wdt:P1329 ?phone }
  OPTIONAL { ?item wdt:P856 ?website }
  OPTIONAL { ?wiki schema:about ?item ; schema:isPartOf <https://zh.wikipedia.org/> }
  SERVICE wikibase:label {
    bd:serviceParam wikibase:language "zh-tw,zh,en" .
    ?item rdfs:label ?itemLabel .
    ?city rdfs:label ?cityLabel .
  }
  SERVICE wikibase:label {
    bd:serviceParam wikibase:language "en" .
    ?item rdfs:label ?itemLabelEn .
  }
}
LIMIT 800
`;

const QUERY_SHELTER = `
SELECT ?item ?itemLabel ?itemLabelEn ?coord ?cityLabel ?wiki WHERE {
  {
    ?item wdt:P31/wdt:P279* wd:Q10831504 .
  } UNION {
    ?item wdt:P31/wdt:P279* wd:Q215635 .
  } UNION {
    ?item wdt:P31/wdt:P279* wd:Q29069 .
  }
  ?item wdt:P17 wd:Q865 .
  ?item wdt:P625 ?coord .
  OPTIONAL { ?item wdt:P131 ?city . }
  OPTIONAL { ?wiki schema:about ?item ; schema:isPartOf <https://zh.wikipedia.org/> }
  SERVICE wikibase:label {
    bd:serviceParam wikibase:language "zh-tw,zh,en" .
    ?item rdfs:label ?itemLabel .
    ?city rdfs:label ?cityLabel .
  }
  SERVICE wikibase:label {
    bd:serviceParam wikibase:language "en" .
    ?item rdfs:label ?itemLabelEn .
  }
}
LIMIT 400
`;

function parsePoint(wkt) {
  const m = /Point\(([-\d.]+) ([-\d.]+)\)/.exec(wkt);
  if (!m) return null;
  return { lon: parseFloat(m[1]), lat: parseFloat(m[2]) };
}

async function fetchSparql(query) {
  const r = await fetch(SPARQL_ENDPOINT + "?format=json&query=" + encodeURIComponent(query), {
    headers: { "User-Agent": "lc1-showcase/0.1 (public-good location platform; bot contact via Wilson)" },
  });
  if (!r.ok) throw new Error(`SPARQL HTTP ${r.status}: ${await r.text().then(t => t.slice(0, 200))}`);
  return r.json();
}

function normalize(data, categoryLabel) {
  const out = [];
  const seen = new Set();
  for (const b of data.results?.bindings ?? []) {
    const coord = parsePoint(b.coord?.value ?? "");
    if (!coord) continue;
    const id = b.item.value.replace(/^.*\//, "");
    if (seen.has(id)) continue;
    seen.add(id);
    const name = b.itemLabel?.value ?? id;
    const nameEn = b.itemLabelEn?.value ?? null;
    out.push({
      id: `wd-${id}`,
      wikidataId: id,
      name,
      nameEn: nameEn && nameEn !== name ? nameEn : null,
      lat: coord.lat,
      lon: coord.lon,
      city: b.cityLabel?.value ?? null,
      address: b.addrZh?.value ?? null,
      phone: b.phone?.value ?? null,
      website: b.website?.value ?? null,
      wikiUrl: b.wiki?.value ?? null,
      categoryLabel,
    });
  }
  return out;
}

async function main() {
  await mkdir(dirname(OUT_MED), { recursive: true });

  console.log("[medical] SPARQL query…");
  const med = await fetchSparql(QUERY_MEDICAL);
  const medList = normalize(med, "medical");
  await writeFile(OUT_MED, JSON.stringify(medList, null, 0));
  console.log(`[medical] wrote ${medList.length} items → ${OUT_MED}`);

  console.log("[shelter-wikidata] SPARQL query…");
  const shel = await fetchSparql(QUERY_SHELTER);
  const shelList = normalize(shel, "shelter");
  await writeFile(OUT_SHEL, JSON.stringify(shelList, null, 0));
  console.log(`[shelter-wikidata] wrote ${shelList.length} items → ${OUT_SHEL}`);

  console.log("[shelter-osm] Overpass bbox query…");
  const osm = await fetchOsmShelters();
  const osmList = normalizeOsm(osm);
  await writeFile(OUT_OSM_SHEL, JSON.stringify(osmList, null, 0));
  console.log(`[shelter-osm] wrote ${osmList.length} items → ${OUT_OSM_SHEL}`);
}

main().catch((e) => { console.error(e); process.exit(1); });
