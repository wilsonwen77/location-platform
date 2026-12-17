// 避難所 FHIR R4 Location resource mapper（PoC、內部建模、不對外送）
// 參考 HL7 FHIR R4 Location: https://www.hl7.org/fhir/R4/location.html
// Wilson 2026-12-17 批准 A 選項：純前端 JSON 匯出、紅線內
import type { ShelterRecord } from "./openDataLoader";

export interface FhirCoding {
  system: string;
  code: string;
  display?: string;
}

export interface FhirCodeableConcept {
  coding: FhirCoding[];
  text?: string;
}

export interface FhirLocation {
  resourceType: "Location";
  id: string;
  status: "active" | "suspended" | "inactive";
  name: string;
  alias?: string[];
  description?: string;
  type?: FhirCodeableConcept[];
  physicalType?: FhirCodeableConcept;
  address?: {
    text?: string;
    city?: string;
    district?: string;
    country?: string;
  };
  position?: {
    longitude: number;
    latitude: number;
  };
  extension?: Array<{
    url: string;
    valueInteger?: number;
    valueString?: string;
  }>;
}

export interface FhirBundleEntry {
  fullUrl: string;
  resource: FhirLocation;
}

export interface FhirBundle {
  resourceType: "Bundle";
  type: "collection";
  timestamp: string;
  total: number;
  entry: FhirBundleEntry[];
}

// 避難所類型對應到 FHIR physical-type code system
// http://terminology.hl7.org/CodeSystem/location-physical-type
function toPhysicalType(shelter: ShelterRecord): FhirCodeableConcept {
  const isBuilding = shelter.shelterBuildingType?.includes("建築物") ?? true;
  return {
    coding: [
      {
        system: "http://terminology.hl7.org/CodeSystem/location-physical-type",
        code: isBuilding ? "bu" : "ro",
        display: isBuilding ? "Building" : "Room",
      },
    ],
  };
}

// kind 對應到自訂 type code system（LC1 avoidance shelter type）
function toLocationType(shelter: ShelterRecord): FhirCodeableConcept[] {
  const kindCode = shelter.kind === "air_raid" ? "AIRRAID" : "EVAC";
  const kindDisplay = shelter.kind === "air_raid" ? "Air-raid Shelter" : "Evacuation Shelter";
  return [
    {
      coding: [
        {
          system: "https://lc1.360port.top/fhir/CodeSystem/shelter-type",
          code: kindCode,
          display: kindDisplay,
        },
      ],
      text: shelter.kind === "air_raid" ? "防空避難" : "疏散避難",
    },
  ];
}

export function toFhirLocation(shelter: ShelterRecord): FhirLocation {
  const addressText = shelter.address?.["zh-TW"];
  const location: FhirLocation = {
    resourceType: "Location",
    id: shelter.id,
    status: "active",
    name: shelter.name["zh-TW"],
    alias: shelter.name.en && shelter.name.en !== shelter.name["zh-TW"] ? [shelter.name.en] : undefined,
    type: toLocationType(shelter),
    physicalType: toPhysicalType(shelter),
    address: {
      text: addressText,
      city: shelter.city,
      district: shelter.district,
      country: "TW",
    },
    position: {
      longitude: shelter.lng,
      latitude: shelter.lat,
    },
  };
  const extensions: FhirLocation["extension"] = [];
  if (shelter.capacity !== undefined) {
    extensions.push({
      url: "https://lc1.360port.top/fhir/StructureDefinition/shelter-capacity",
      valueInteger: shelter.capacity,
    });
  }
  if (shelter.shelterBuildingType) {
    extensions.push({
      url: "https://lc1.360port.top/fhir/StructureDefinition/shelter-building-type",
      valueString: shelter.shelterBuildingType,
    });
  }
  if (shelter.source) {
    extensions.push({
      url: "https://lc1.360port.top/fhir/StructureDefinition/data-source",
      valueString: shelter.source,
    });
  }
  if (extensions.length > 0) {
    location.extension = extensions;
  }
  return location;
}

export function exportShelterBundle(shelters: readonly ShelterRecord[]): FhirBundle {
  const entries = shelters.map((s) => ({
    fullUrl: `https://lc1.360port.top/fhir/Location/${s.id}`,
    resource: toFhirLocation(s),
  }));
  return {
    resourceType: "Bundle",
    type: "collection",
    timestamp: new Date().toISOString(),
    total: entries.length,
    entry: entries,
  };
}

export function downloadFhirBundle(shelters: readonly ShelterRecord[], filename = "shelters.fhir.json"): void {
  const bundle = exportShelterBundle(shelters);

  // 匯出前跑輕量 FHIR R4 validator、不合法 console.warn 但不擋下載（PoC 開發模式）
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  import("./fhirValidator").then(({ validateFhirBundle }) => {
    const result = validateFhirBundle(bundle);
    if (!result.valid) {
      console.warn(`[FHIR validator] Bundle 有 ${result.errors.length} 個 error、${result.warnings.length} 個 warning`);
      console.table(result.errors.slice(0, 20));
      if (result.errors.length > 20) {
        console.warn(`...另 ${result.errors.length - 20} 個 error 省略`);
      }
    } else if (result.warnings.length > 0) {
      console.info(`[FHIR validator] Bundle valid、但有 ${result.warnings.length} 個 warning`);
    } else {
      console.info(`[FHIR validator] Bundle valid、${bundle.total} 筆 Location resource 全部合格 ✅`);
    }
  }).catch((err) => {
    console.warn("[FHIR validator] 載入失敗、略過驗證：", err);
  });

  const json = JSON.stringify(bundle, null, 2);
  const blob = new Blob([json], { type: "application/fhir+json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
