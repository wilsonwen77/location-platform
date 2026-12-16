// 示意 POI 資料：醫療機構 + 避難所、台北為主。
// 欄位比照 data.gov.tw 公開欄位（衛福部醫事機構、消防署避難收容處所）、未來 loader 可直接替換。
// 真實座標＋示意屬性（容量/電話為 demo、非權威值）。

export type MedicalKind = "hospital" | "clinic" | "pharmacy";
export type ShelterKind = "air_raid" | "evacuation";
export type PoiKind = MedicalKind | ShelterKind;

export interface Poi {
  id: string;
  kind: PoiKind;
  category: "medical" | "shelter";
  name: { "zh-TW": string; en: string };
  lng: number;
  lat: number;
  address?: { "zh-TW": string; en: string };
  phone?: string;
  capacity?: number;
  hazards?: readonly string[];
  note?: { "zh-TW": string; en: string };
  // F2 可選欄位：Wikidata / 官方網站（醫院 open data 常帶）
  wikiUrl?: string;      // zh.wikipedia.org 頁面
  website?: string;      // 官方網站
  wikidataId?: string;   // Q-id、用於 fetch wiki summary
}

export const MEDICAL_POIS: readonly Poi[] = [
  { id: "med-ntu", kind: "hospital", category: "medical", name: { "zh-TW": "台大醫院", en: "NTU Hospital" }, lng: 121.5195, lat: 25.0411, address: { "zh-TW": "台北市中正區中山南路 7 號", en: "No.7, Zhongshan S. Rd., Zhongzheng" }, phone: "02-2312-3456" },
  { id: "med-vghtpe", kind: "hospital", category: "medical", name: { "zh-TW": "台北榮總", en: "Taipei Veterans Hospital" }, lng: 121.5205, lat: 25.1206, address: { "zh-TW": "台北市北投區石牌路二段 201 號", en: "Shipai Rd. Sec.2, Beitou" }, phone: "02-2871-2121" },
  { id: "med-mkh", kind: "hospital", category: "medical", name: { "zh-TW": "馬偕醫院", en: "Mackay Memorial Hospital" }, lng: 121.5295, lat: 25.0587, address: { "zh-TW": "台北市中山區中山北路二段 92 號", en: "Zhongshan N. Rd. Sec.2, Zhongshan" }, phone: "02-2543-3535" },
  { id: "med-tsgh", kind: "hospital", category: "medical", name: { "zh-TW": "三軍總醫院", en: "Tri-Service General Hospital" }, lng: 121.5595, lat: 25.0735, address: { "zh-TW": "台北市內湖區成功路二段 325 號", en: "Chenggong Rd. Sec.2, Neihu" }, phone: "02-8792-3311" },
  { id: "med-cgmh", kind: "hospital", category: "medical", name: { "zh-TW": "林口長庚", en: "Linkou Chang Gung Hospital" }, lng: 121.3743, lat: 25.0760, address: { "zh-TW": "桃園市龜山區復興街 5 號", en: "Fuxing St., Guishan" }, phone: "03-328-1200" },
  { id: "med-ren-ai", kind: "hospital", category: "medical", name: { "zh-TW": "台北市立聯合醫院仁愛院區", en: "Taipei City Hospital Renai" }, lng: 121.5476, lat: 25.0372, phone: "02-2709-3600" },
  { id: "med-heping", kind: "hospital", category: "medical", name: { "zh-TW": "聯合醫院和平院區", en: "Taipei City Hospital Heping" }, lng: 121.5099, lat: 25.0345, phone: "02-2388-9595" },
  { id: "med-wanfang", kind: "hospital", category: "medical", name: { "zh-TW": "萬芳醫院", en: "Wan Fang Hospital" }, lng: 121.5583, lat: 24.9995, phone: "02-2930-7930" },
  { id: "med-shinkong", kind: "hospital", category: "medical", name: { "zh-TW": "新光醫院", en: "Shin Kong Hospital" }, lng: 121.5245, lat: 25.0881, phone: "02-2833-2211" },
  { id: "med-cathay", kind: "hospital", category: "medical", name: { "zh-TW": "國泰綜合醫院", en: "Cathay General Hospital" }, lng: 121.5529, lat: 25.0348, phone: "02-2708-2121" },
  { id: "med-shuanghe", kind: "hospital", category: "medical", name: { "zh-TW": "雙和醫院", en: "Shuang Ho Hospital" }, lng: 121.5112, lat: 24.9992, phone: "02-2249-0088" },
  { id: "med-zhongshan", kind: "hospital", category: "medical", name: { "zh-TW": "中山醫院", en: "Chung Shan Hospital" }, lng: 121.5300, lat: 25.0620, phone: "02-2708-1166" },
  { id: "clinic-dongqu", kind: "clinic", category: "medical", name: { "zh-TW": "東區家醫診所", en: "East District Family Clinic" }, lng: 121.5494, lat: 25.0415, phone: "02-2721-xxxx" },
  { id: "clinic-xinyi", kind: "clinic", category: "medical", name: { "zh-TW": "信義內科診所", en: "Xinyi Internal Medicine" }, lng: 121.5680, lat: 25.0336 },
  { id: "clinic-daan", kind: "clinic", category: "medical", name: { "zh-TW": "大安耳鼻喉科", en: "Daan ENT Clinic" }, lng: 121.5436, lat: 25.0260 },
  { id: "clinic-wenshan", kind: "clinic", category: "medical", name: { "zh-TW": "文山家醫診所", en: "Wenshan Family Clinic" }, lng: 121.5700, lat: 24.9900 },
  { id: "clinic-zhongshan", kind: "clinic", category: "medical", name: { "zh-TW": "中山兒科診所", en: "Zhongshan Pediatric" }, lng: 121.5260, lat: 25.0630 },
  { id: "pharm-watsons-zhongzheng", kind: "pharmacy", category: "medical", name: { "zh-TW": "屈臣氏中正店", en: "Watsons Zhongzheng" }, lng: 121.5176, lat: 25.0425 },
  { id: "pharm-cosmed-xinyi", kind: "pharmacy", category: "medical", name: { "zh-TW": "康是美信義店", en: "Cosmed Xinyi" }, lng: 121.5671, lat: 25.0338 },
  { id: "pharm-dahua-daan", kind: "pharmacy", category: "medical", name: { "zh-TW": "大華藥局大安店", en: "Dahua Pharmacy Daan" }, lng: 121.5440, lat: 25.0265 },
];

export const SHELTER_POIS: readonly Poi[] = [
  { id: "shel-daan-park", kind: "evacuation", category: "shelter", name: { "zh-TW": "大安森林公園", en: "Daan Forest Park" }, lng: 121.5366, lat: 25.0290, capacity: 15000, hazards: ["typhoon", "flood", "earthquake"] },
  { id: "shel-youth-park", kind: "evacuation", category: "shelter", name: { "zh-TW": "青年公園", en: "Youth Park" }, lng: 121.5057, lat: 25.0342, capacity: 10000, hazards: ["typhoon", "earthquake"] },
  { id: "shel-cks-memorial", kind: "evacuation", category: "shelter", name: { "zh-TW": "中正紀念堂廣場", en: "CKS Memorial Plaza" }, lng: 121.5218, lat: 25.0351, capacity: 20000, hazards: ["typhoon", "earthquake"] },
  { id: "shel-sun-memorial", kind: "evacuation", category: "shelter", name: { "zh-TW": "國父紀念館廣場", en: "SYS Memorial Plaza" }, lng: 121.5602, lat: 25.0397, capacity: 12000, hazards: ["typhoon", "earthquake"] },
  { id: "shel-dahu-park", kind: "evacuation", category: "shelter", name: { "zh-TW": "大湖公園", en: "Dahu Park" }, lng: 121.6020, lat: 25.0840, capacity: 8000, hazards: ["typhoon", "earthquake"] },
  { id: "shel-shuangxi-park", kind: "evacuation", category: "shelter", name: { "zh-TW": "雙溪公園", en: "Shuangxi Park" }, lng: 121.5319, lat: 25.1065, capacity: 5000, hazards: ["typhoon"] },
  { id: "shel-ar-neihu-sc", kind: "air_raid", category: "shelter", name: { "zh-TW": "內湖運動中心 B2 防空", en: "Neihu Sports Center B2 Air-raid" }, lng: 121.5920, lat: 25.0825, capacity: 1200 },
  { id: "shel-ar-city-hall-mrt", kind: "air_raid", category: "shelter", name: { "zh-TW": "市政府捷運站地下街防空", en: "City Hall MRT Underground" }, lng: 121.5676, lat: 25.0381, capacity: 3500 },
  { id: "shel-ar-taipei-main", kind: "air_raid", category: "shelter", name: { "zh-TW": "台北車站地下街防空", en: "Taipei Main Station Underground" }, lng: 121.5170, lat: 25.0478, capacity: 8000 },
  { id: "shel-ar-ximen-mrt", kind: "air_raid", category: "shelter", name: { "zh-TW": "西門捷運站地下街防空", en: "Ximen MRT Underground" }, lng: 121.5080, lat: 25.0420, capacity: 4000 },
  { id: "shel-ar-zhongshan", kind: "air_raid", category: "shelter", name: { "zh-TW": "中山地下街防空", en: "Zhongshan Underground Mall" }, lng: 121.5230, lat: 25.0520, capacity: 5500 },
  { id: "shel-ar-tech-building", kind: "air_raid", category: "shelter", name: { "zh-TW": "科技大樓站防空避難", en: "Technology Bldg. MRT Air-raid" }, lng: 121.5435, lat: 25.0260, capacity: 1800 },
];

export const ALL_POIS: readonly Poi[] = [...MEDICAL_POIS, ...SHELTER_POIS];

export const POI_COLORS: Record<PoiKind, string> = {
  hospital: "#ea4335",
  clinic: "#fbbc04",
  pharmacy: "#34a853",
  air_raid: "#2563eb",
  evacuation: "#ea580c",
};

export const POI_GLYPHS: Record<PoiKind, string> = {
  hospital: "🏥",
  clinic: "➕",
  pharmacy: "💊",
  air_raid: "🛡️",
  evacuation: "🏘️",
};
