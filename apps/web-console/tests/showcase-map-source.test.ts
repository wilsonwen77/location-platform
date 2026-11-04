import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const source = readFileSync(new URL("../src/previews/GovernmentMapPreview.tsx", import.meta.url), "utf8");
const showcaseSource = readFileSync(new URL("../src/previews/UIShowcaseBoard.tsx", import.meta.url), "utf8");
const i3sSource = readFileSync(new URL("../src/previews/GovernmentI3SPreview.tsx", import.meta.url), "utf8");

test("台北101展示板使用本機免費 PMTiles 台灣底圖並保留來源標示", () => {
  assert.match(source, /basemap\/taiwan\.pmtiles/);
  assert.match(source, /OpenMapTiles/);
  assert.match(source, /OpenStreetMap/);
  assert.match(source, /台北101/);
});

test("展示板預設採指揮中心視覺（Ocean Command + 黑底 + 夜間），其他配色仍可切換", () => {
  assert.match(showcaseSource, /useState<ThemeKey>\("command"\)/);
  assert.match(showcaseSource, /useState<TimeKey>\("night"\)/);
  assert.match(showcaseSource, /useState<SurfaceKey>\("black"\)/);
  assert.match(showcaseSource, /surface === "care"/);
  assert.match(showcaseSource, /surface === "google"/);
});

test("政府免費 I3S 使用網頁 3D 渲染器並保留底圖切換", () => {
  assert.match(i3sSource, /LOD1_2025\/SceneServer\/layers\/0/);
  assert.match(i3sSource, /i3s\.nlsc\.gov\.tw\/building\/i3s\/SceneServer\/layers\/4/);
  assert.match(source, /高雄/);
  assert.match(i3sSource, /js\.arcgis\.com\/4\.32/);
  assert.match(i3sSource, /esri\/views\/SceneView/);
  assert.match(i3sSource, /esri\/layers\/SceneLayer/);
  assert.match(source, /GovernmentI3SPreview/);
  assert.match(source, />3D</);
  assert.match(source, />2D</);
});
