// data.gov.tw 開放資料 loader：優先讀 /opendata/*.csv、失敗則 fallback demo。
// 建議用法：
//   把 data.gov.tw 下載的 CSV 命名為 medical.csv / shelter.csv、放到 public/opendata/
//   前端 fetch("/opendata/medical.csv") 即可讀取、無 CORS 問題、部署也能用。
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

export interface LoadResult {
  medical: readonly Poi[];
  shelter: readonly Poi[];
  medicalSource: "open-data" | "demo";
  shelterSource: "open-data" | "demo";
  errors: readonly string[];
}

export async function loadOpenData(): Promise<LoadResult> {
  const errors: string[] = [];
  const [medResult, shelResult] = await Promise.all([
    tryLoadMedical().catch((e) => { errors.push(`medical: ${(e as Error).message}`); return null; }),
    tryLoadShelter().catch((e) => { errors.push(`shelter: ${(e as Error).message}`); return null; }),
  ]);
  return {
    medical: medResult && medResult.length > 0 ? medResult : [...MEDICAL_POIS],
    shelter: shelResult && shelResult.length > 0 ? shelResult : [...SHELTER_POIS],
    medicalSource: medResult && medResult.length > 0 ? "open-data" : "demo",
    shelterSource: shelResult && shelResult.length > 0 ? "open-data" : "demo",
    errors,
  };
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
