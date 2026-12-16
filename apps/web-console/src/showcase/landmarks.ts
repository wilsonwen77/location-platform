// 五都重點地標（公益示範用），coord=[lon,lat], height=公尺, 用於在 city3d basemap 上加標籤強調。
// 真實建築形狀仍依 OSM extrusion、但此檔確保名稱與高度顯示正確。
export interface Landmark {
  id: string;
  name: { "zh-TW": string; en: string };
  coord: [number, number];
  height: number;
  category: "tower" | "govt" | "memorial" | "station" | "stadium" | "park";
}

export const LANDMARKS: Landmark[] = [
  // 台北
  { id: "taipei-101", name: { "zh-TW": "台北 101", en: "Taipei 101" }, coord: [121.56474, 25.03360], height: 508, category: "tower" },
  { id: "taipei-city-hall", name: { "zh-TW": "台北市政府", en: "Taipei City Hall" }, coord: [121.56556, 25.03775], height: 60, category: "govt" },
  { id: "taipei-main-station", name: { "zh-TW": "台北車站", en: "Taipei Main Station" }, coord: [121.51733, 25.04776], height: 30, category: "station" },
  { id: "cks-memorial", name: { "zh-TW": "中正紀念堂", en: "CKS Memorial Hall" }, coord: [121.52183, 25.03468], height: 70, category: "memorial" },
  { id: "presidential-office", name: { "zh-TW": "總統府", en: "Presidential Office" }, coord: [121.51208, 25.04030], height: 40, category: "govt" },
  { id: "taipei-arena", name: { "zh-TW": "台北小巨蛋", en: "Taipei Arena" }, coord: [121.55121, 25.05139], height: 35, category: "stadium" },
  { id: "taipei-dome", name: { "zh-TW": "台北大巨蛋", en: "Taipei Dome" }, coord: [121.55960, 25.04341], height: 70, category: "stadium" },
  { id: "sun-yat-sen-memorial", name: { "zh-TW": "國父紀念館", en: "Sun Yat-sen Memorial Hall" }, coord: [121.56035, 25.03999], height: 30, category: "memorial" },
  { id: "elephant-mountain", name: { "zh-TW": "象山", en: "Elephant Mountain" }, coord: [121.57111, 25.02778], height: 183, category: "park" },

  // 新北
  { id: "nt-city-hall", name: { "zh-TW": "新北市政府", en: "New Taipei City Hall" }, coord: [121.46425, 25.01222], height: 140, category: "govt" },
  { id: "banqiao-station", name: { "zh-TW": "板橋車站", en: "Banqiao Station" }, coord: [121.46397, 25.01494], height: 35, category: "station" },

  // 桃園
  { id: "taoyuan-city-hall", name: { "zh-TW": "桃園市政府", en: "Taoyuan City Hall" }, coord: [121.30417, 24.99333], height: 45, category: "govt" },
  { id: "taoyuan-airport-t1", name: { "zh-TW": "桃園機場 T1", en: "Taoyuan Airport T1" }, coord: [121.22806, 25.07778], height: 40, category: "station" },

  // 台中
  { id: "taichung-city-hall", name: { "zh-TW": "台中市政府", en: "Taichung City Hall" }, coord: [120.64583, 24.16167], height: 55, category: "govt" },
  { id: "taichung-station", name: { "zh-TW": "台中車站", en: "Taichung Station" }, coord: [120.68472, 24.13694], height: 35, category: "station" },
  { id: "taichung-national-opera", name: { "zh-TW": "台中國家歌劇院", en: "National Taichung Theater" }, coord: [120.64028, 24.16139], height: 36, category: "memorial" },

  // 高雄
  { id: "kh-city-hall", name: { "zh-TW": "高雄市政府", en: "Kaohsiung City Hall" }, coord: [120.31161, 22.62056], height: 40, category: "govt" },
  { id: "kh-85-sky-tower", name: { "zh-TW": "高雄 85 大樓", en: "85 Sky Tower (Kaohsiung)" }, coord: [120.30139, 22.61194], height: 378, category: "tower" },
  { id: "kh-main-station", name: { "zh-TW": "高雄車站", en: "Kaohsiung Main Station" }, coord: [120.30250, 22.63972], height: 30, category: "station" },
  { id: "kh-dome", name: { "zh-TW": "高雄巨蛋", en: "Kaohsiung Arena" }, coord: [120.30417, 22.65694], height: 45, category: "stadium" },
];

// 給 maplibre source="geojson" 使用。
export function landmarksGeoJSON(): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: LANDMARKS.map((l) => ({
      type: "Feature",
      properties: {
        id: l.id,
        name_zh: l.name["zh-TW"],
        name_en: l.name.en,
        height: l.height,
        category: l.category,
      },
      geometry: { type: "Point", coordinates: l.coord },
    })),
  };
}
