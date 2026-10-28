// 防護圖層：避難所點位。
// POC 用範例點位（台北示意）；正式資料來源＝data.gov.tw：
//  - 防空疏散避難設施（警政署，各縣市 CSV，含緯經度＋容納人數）
//  - 避難收容處所（消防署 KML／NCHC 點位檔，含經緯度＋適用災害別）
// 之後以載入 CSV/KML→GeoJSON 取代本範例。

export type ShelterKind = "air_raid" | "evacuation";

export interface Shelter {
  id: string;
  kind: ShelterKind;
  name: string;
  lng: number;
  lat: number;
  capacity?: number;
  hazards?: string[]; // 適用災害別（避難收容）
}

export const SHELTER_COLORS: Record<ShelterKind, string> = {
  air_raid: "#2563eb", // 防空避難＝藍
  evacuation: "#ea580c", // 颱風/水災避難收容＝橘
};

export const SHELTER_LABELS: Record<ShelterKind, string> = {
  air_raid: "防空避難",
  evacuation: "颱風/水災避難收容",
};

// 範例點位（示意，非官方清單）。正式接 data.gov.tw 後移除。
export const SAMPLE_SHELTERS: Shelter[] = [
  { id: "ar-1", kind: "air_raid", name: "市府轉運站地下避難（範例）", lng: 121.5654, lat: 25.0415, capacity: 1200 },
  { id: "ar-2", kind: "air_raid", name: "大安森林公園地下（範例）", lng: 121.5355, lat: 25.0300, capacity: 2000 },
  { id: "ar-3", kind: "air_raid", name: "台北車站地下街（範例）", lng: 121.5170, lat: 25.0478, capacity: 3000 },
  { id: "ev-1", kind: "evacuation", name: "中山國中活動中心（範例）", lng: 121.5440, lat: 25.0610, capacity: 400, hazards: ["颱風", "水災"] },
  { id: "ev-2", kind: "evacuation", name: "萬華運動中心（範例）", lng: 121.4990, lat: 25.0330, capacity: 600, hazards: ["水災"] },
];
