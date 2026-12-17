// 開放資料 loader、三層優先序：
//   1. /data/taipei-shelters.geojson（已內附 6052 筆台北市防空避難、data.taipei 政府資料）
//   2. /opendata/wikidata-medical.json（Wikidata SPARQL 拉的 183 筆台灣醫院、有 wiki 連結）
//   3. /opendata/{medical|shelter}.csv（如 Wilson 另外下載 data.gov.tw CSV 放進來）
//   4. 示意資料（poiData.ts MEDICAL_POIS / SHELTER_POIS）
//
// 欄位對應（彈性、容錯）：
//   name  ← "機構名稱" | "名稱" | "name"
//   lat   ← "緯度" | "lat" | "latitude" | "Y"
//   lng   ← "經度" | "lng" | "longitude" | "X"
//   addr  ← "地址" | "address"
//   phone ← "電話" | "phone" | "tel"
//   kind  ← "類型" | "kind" | "type"（醫療映射 hospital/clinic/pharmacy；避難所映射 air_raid/evacuation）
//   cap   ← "容量" | "可容納人數" | "capacity"
//
// 衛福部醫事機構 CSV 常不含經緯度；此 loader 會過濾無座標資料、保留 demo。
import { MEDICAL_POIS, SHELTER_POIS, type Poi, type MedicalKind, type ShelterKind } from "./poiData";

const MED_URL = "/opendata/medical.csv";
const SHEL_URL = "/opendata/shelter.csv";
const WIKIDATA_MED_URL = "/opendata/wikidata-medical.json";
const TAIPEI_SHELTER_URL = "/data/taipei-shelters.geojson";
const NTPC_SHELTER_URL = "/data/ntpc-shelters.geojson";
const TAOYUAN_SHELTER_URL = "/data/taoyuan-shelters.geojson";

// 新北 29 區白名單（geocode 腳本的 CSV parse 把部分非行政區值寫進了 district 欄；用白名單清掉）
const NTPC_DISTRICTS = new Set([
  "板橋區", "三重區", "中和區", "永和區", "新莊區", "新店區", "土城區", "蘆洲區",
  "樹林區", "鶯歌區", "三峽區", "淡水區", "汐止區", "瑞芳區", "五股區", "泰山區",
  "林口區", "八里區", "深坑區", "石碇區", "坪林區", "三芝區", "石門區", "金山區",
  "萬里區", "平溪區", "雙溪區", "貢寮區", "烏來區",
]);

export type DataSource = "taipei-opendata" | "wikidata" | "csv" | "demo";

export interface ShelterRecord {
  id: string;
  kind: "air_raid" | "evacuation";
  category: "shelter";
  name: { "zh-TW": string; en: string };
  lng: number;
  lat: number;
  district?: string;
  city?: string;
  address?: { "zh-TW": string; en: string };
  capacity?: number;
  shelterBuildingType?: string;  // "公有建築物" / "私有建築物"
  source: DataSource;
}

export interface MedicalRecord extends Poi {
  city?: string;
  district?: string;
  wikiUrl?: string;
  website?: string;
  source: DataSource;
}

export interface LoadResult {
  medical: readonly Poi[];
  shelter: readonly Poi[];
  medicalFull: readonly MedicalRecord[];
  shelterFull: readonly ShelterRecord[];
  medicalSource: DataSource;
  shelterSource: DataSource;
  errors: readonly string[];
}

export async function loadOpenData(): Promise<LoadResult> {
  const errors: string[] = [];

  // 醫療優先：Wikidata JSON > CSV > demo
  const wikimed = await tryLoadWikidataMedical().catch((e) => { errors.push(`wikidata-medical: ${(e as Error).message}`); return null; });
  const csvMed = !wikimed || wikimed.length === 0 ? await tryLoadMedical().catch((e) => { errors.push(`csv-medical: ${(e as Error).message}`); return null; }) : null;

  // 避難所：台北 geojson (6052 筆) + 新北 geojson (578 筆) 合併；若都失敗才降回 CSV/demo
  const taipeiShel = await tryLoadTaipeiShelters().catch((e) => { errors.push(`taipei-shelter: ${(e as Error).message}`); return null; });
  const ntpcShel = await tryLoadNTPCShelters().catch((e) => { errors.push(`ntpc-shelter: ${(e as Error).message}`); return null; });
  const taoyuanShel = await tryLoadCityShelters(TAOYUAN_SHELTER_URL, "桃園市", "tao").catch((e) => { errors.push(`taoyuan-shelter: ${(e as Error).message}`); return null; });
  const combinedGeo: ShelterRecord[] = [...(taipeiShel ?? []), ...(ntpcShel ?? []), ...(taoyuanShel ?? [])];
  const csvShel = combinedGeo.length === 0 ? await tryLoadShelter().catch((e) => { errors.push(`csv-shelter: ${(e as Error).message}`); return null; }) : null;

  const medicalFull: readonly MedicalRecord[] =
    wikimed && wikimed.length > 0 ? wikimed
    : csvMed && csvMed.length > 0 ? csvMed.map((p) => ({ ...p, source: "csv" as DataSource }))
    : MEDICAL_POIS.map((p) => ({ ...p, source: "demo" as DataSource }));

  const shelterFull: readonly ShelterRecord[] =
    combinedGeo.length > 0 ? combinedGeo
    : csvShel && csvShel.length > 0 ? csvShel.map((p) => ({
        id: p.id, kind: (p as { kind: "air_raid" | "evacuation" }).kind, category: "shelter" as const,
        name: p.name, lng: p.lng, lat: p.lat, address: p.address, source: "csv" as DataSource,
      }))
    : SHELTER_POIS.map((p) => ({
        id: p.id, kind: (p as { kind: "air_raid" | "evacuation" }).kind, category: "shelter" as const,
        name: p.name, lng: p.lng, lat: p.lat, address: p.address, source: "demo" as DataSource,
      }));

  const medicalSource: DataSource =
    wikimed && wikimed.length > 0 ? "wikidata"
    : csvMed && csvMed.length > 0 ? "csv" : "demo";
  const shelterSource: DataSource =
    combinedGeo.length > 0 ? "taipei-opendata"
    : csvShel && csvShel.length > 0 ? "csv" : "demo";

  return {
    medical: medicalFull as readonly Poi[],
    shelter: shelterFull as readonly Poi[],
    medicalFull,
    shelterFull,
    medicalSource,
    shelterSource,
    errors,
  };
}

interface WikidataMedItem {
  id: string;
  wikidataId: string;
  name: string;
  nameEn: string | null;
  lat: number;
  lon: number;
  city: string | null;
  address: string | null;
  phone: string | null;
  website: string | null;
  wikiUrl: string | null;
}

async function tryLoadWikidataMedical(): Promise<MedicalRecord[]> {
  const resp = await fetch(WIKIDATA_MED_URL);
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  const list = (await resp.json()) as WikidataMedItem[];
  return list.map((it) => ({
    id: it.id,
    kind: "hospital" as MedicalKind,
    category: "medical" as const,
    name: { "zh-TW": it.name, en: it.nameEn ?? it.name },
    lng: it.lon,
    lat: it.lat,
    address: it.address ? { "zh-TW": it.address, en: it.address } : undefined,
    phone: it.phone ?? undefined,
    city: it.city ?? undefined,
    district: undefined,
    wikiUrl: it.wikiUrl ?? undefined,
    website: it.website ?? undefined,
    source: "wikidata" as DataSource,
  }));
}

interface TaipeiShelterFeature {
  type: "Feature";
  geometry: { type: "Point"; coordinates: [number, number] };
  properties: {
    kind: "air_raid" | "evacuation";
    name: string;
    type?: string;
    district?: string;
    address?: string;
    capacity?: number;
  };
}

interface NTPCShelterFeature {
  type: "Feature";
  geometry: { type: "Point"; coordinates: [number, number] };
  properties: {
    kind?: "evacuation";
    name: string;
    type?: string;
    district?: string;
    address?: string;
    capacity?: number;
    hazards?: string[];
  };
}

async function tryLoadNTPCShelters(): Promise<ShelterRecord[]> {
  const resp = await fetch(NTPC_SHELTER_URL);
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  const data = (await resp.json()) as { features: NTPCShelterFeature[] };
  return data.features.map((f, i) => {
    const rawDist = f.properties.district;
    const district = rawDist && NTPC_DISTRICTS.has(rawDist) ? rawDist : "其他區";
    return {
      id: `ntpc-shel-${i}`,
      kind: "evacuation" as const,
      category: "shelter" as const,
      name: { "zh-TW": f.properties.name, en: f.properties.name },
      lng: f.geometry.coordinates[0],
      lat: f.geometry.coordinates[1],
      district,
      city: "新北市",
      address: f.properties.address ? { "zh-TW": f.properties.address, en: f.properties.address } : undefined,
      capacity: f.properties.capacity,
      shelterBuildingType: f.properties.type,
      source: "taipei-opendata" as DataSource,
    };
  });
}

// 通用 city shelter loader（桃園／台中／台南／高雄等共用 schema：由 build-city-shelters-geojson.mjs 產出）
async function tryLoadCityShelters(url: string, cityName: string, idPrefix: string): Promise<ShelterRecord[]> {
  const resp = await fetch(url);
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  const data = (await resp.json()) as { features: Array<{ geometry: { coordinates: [number, number] }; properties: { kind: "air_raid" | "evacuation"; name: string; type?: string; district?: string; address?: string; capacity?: number } }> };
  return data.features.map((f, i) => ({
    id: `${idPrefix}-shel-${i}`,
    kind: f.properties.kind,
    category: "shelter" as const,
    name: { "zh-TW": f.properties.name, en: f.properties.name },
    lng: f.geometry.coordinates[0],
    lat: f.geometry.coordinates[1],
    district: f.properties.district,
    city: cityName,
    address: f.properties.address ? { "zh-TW": f.properties.address, en: f.properties.address } : undefined,
    capacity: f.properties.capacity,
    shelterBuildingType: f.properties.type,
    source: "taipei-opendata" as DataSource,
  }));
}

async function tryLoadTaipeiShelters(): Promise<ShelterRecord[]> {
  const resp = await fetch(TAIPEI_SHELTER_URL);
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  const data = (await resp.json()) as { features: TaipeiShelterFeature[] };
  return data.features.map((f, i) => ({
    id: `tp-shel-${i}`,
    kind: f.properties.kind,
    category: "shelter" as const,
    name: { "zh-TW": f.properties.name, en: f.properties.name },
    lng: f.geometry.coordinates[0],
    lat: f.geometry.coordinates[1],
    district: f.properties.district,
    city: "臺北市",
    address: f.properties.address ? { "zh-TW": f.properties.address, en: f.properties.address } : undefined,
    capacity: f.properties.capacity,
    shelterBuildingType: f.properties.type,
    source: "taipei-opendata" as DataSource,
  }));
}

async function tryLoadMedical(): Promise<Poi[]> {
  const resp = await fetch(MED_URL);
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  const text = await resp.text();
  const rows = parseCsv(text);
  const pois: Poi[] = [];
  for (let i = 0; i < rows.length; i++) {
    const row = rows[i]!;
    const lat = numField(row, ["緯度", "lat", "latitude", "Y"]);
    const lng = numField(row, ["經度", "lng", "longitude", "X"]);
    if (lat === null || lng === null) continue;
    const name = strField(row, ["機構名稱", "名稱", "name"]) ?? `(unnamed #${i})`;
    const kindRaw = (strField(row, ["類型", "kind", "type"]) ?? "hospital").toLowerCase();
    const kind: MedicalKind = kindRaw.includes("藥") || kindRaw.includes("pharmacy") ? "pharmacy"
      : kindRaw.includes("診") || kindRaw.includes("clinic") ? "clinic"
      : "hospital";
    pois.push({
      id: `med-opendata-${i}`,
      kind,
      category: "medical",
      name: { "zh-TW": name, en: name },
      lng,
      lat,
      address: pickAddress(row),
      phone: strField(row, ["電話", "phone", "tel"]) ?? undefined,
    });
  }
  return pois;
}

async function tryLoadShelter(): Promise<Poi[]> {
  const resp = await fetch(SHEL_URL);
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  const text = await resp.text();
  const rows = parseCsv(text);
  const pois: Poi[] = [];
  for (let i = 0; i < rows.length; i++) {
    const row = rows[i]!;
    const lat = numField(row, ["緯度", "lat", "latitude", "Y"]);
    const lng = numField(row, ["經度", "lng", "longitude", "X"]);
    if (lat === null || lng === null) continue;
    const name = strField(row, ["名稱", "避難處所名稱", "name"]) ?? `(unnamed #${i})`;
    const kindRaw = (strField(row, ["類型", "kind", "type"]) ?? "").toLowerCase();
    const kind: ShelterKind = kindRaw.includes("防空") || kindRaw.includes("air") ? "air_raid" : "evacuation";
    const capStr = strField(row, ["容量", "可容納人數", "capacity"]);
    pois.push({
      id: `shel-opendata-${i}`,
      kind,
      category: "shelter",
      name: { "zh-TW": name, en: name },
      lng,
      lat,
      address: pickAddress(row),
      capacity: capStr ? Number(capStr.replace(/[^\d]/g, "")) || undefined : undefined,
    });
  }
  return pois;
}

// --- 工具 ---
function parseCsv(text: string): Record<string, string>[] {
  // 最小 CSV：拆行拆逗號、不處理引號內逗號（demo 用、真實資料若有複雜 case 需換 papaparse）。
  const clean = text.replace(/^﻿/, "").replace(/\r/g, "");
  const lines = clean.split("\n").filter((l) => l.trim().length > 0);
  if (lines.length < 2) return [];
  const headers = lines[0]!.split(",").map((h) => h.trim());
  const rows: Record<string, string>[] = [];
  for (let i = 1; i < lines.length; i++) {
    const cells = lines[i]!.split(",");
    const row: Record<string, string> = {};
    headers.forEach((h, j) => { row[h] = (cells[j] ?? "").trim(); });
    rows.push(row);
  }
  return rows;
}

function strField(row: Record<string, string>, keys: readonly string[]): string | null {
  for (const k of keys) {
    const v = row[k];
    if (v !== undefined && v !== "") return v;
  }
  return null;
}

function numField(row: Record<string, string>, keys: readonly string[]): number | null {
  const s = strField(row, keys);
  if (s === null) return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

function pickAddress(row: Record<string, string>): { "zh-TW": string; en: string } | undefined {
  const addr = strField(row, ["地址", "address"]);
  return addr ? { "zh-TW": addr, en: addr } : undefined;
}
