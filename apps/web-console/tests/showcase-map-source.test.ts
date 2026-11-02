import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const source = readFileSync(new URL("../src/previews/GovernmentMapPreview.tsx", import.meta.url), "utf8");
const showcaseSource = readFileSync(new URL("../src/previews/UIShowcaseBoard.tsx", import.meta.url), "utf8");

test("台北101展示板使用本機免費 PMTiles 台灣底圖並保留來源標示", () => {
  assert.match(source, /basemap\/taiwan\.pmtiles/);
  assert.match(source, /OpenMapTiles/);
  assert.match(source, /OpenStreetMap/);
  assert.match(source, /台北101/);
});

test("展示板預設使用 Google 白底，但保留其他配色切換", () => {
  assert.match(showcaseSource, /useState<SurfaceKey>\("google"\)/);
  assert.match(showcaseSource, /surface === "care"/);
  assert.match(showcaseSource, /surface === "black"/);
});
