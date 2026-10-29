#!/usr/bin/env node
// 為自架底圖的每個字型範圍補齊「合法空 glyph PBF」佔位檔。
//
// 為什麼需要：maplibre 符號層（地名/路名）會向 /fonts/{fontstack}/{range}.pbf 要字型。
// 缺檔時 vite dev 或靜態站會以 index.html（HTML）回退；maplibre worker 把 HTML 當
// protobuf 解析會丟「Unimplemented type: 4」，並讓「整塊向量磚」errored → 底圖全白。
// 解法：每個範圍都備妥合法 PBF——有真實字的保留真實 glyph，其餘放合法空 glyph 佔位。
// 中日韓字本就由 maplibre 的 localIdeographFontFamily 用系統字型渲染，空佔位不影響。
//
// 冪等：已存在的檔（含真實字型）不覆寫。重跑只補缺的範圍。
// 用法：node scripts/gen-empty-glyphs.mjs
import { writeFileSync, existsSync, readdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const FONTS_DIR = join(ROOT, "public", "fonts");

function varint(n) {
  const out = [];
  while (n > 0x7f) { out.push((n & 0x7f) | 0x80); n >>>= 7; }
  out.push(n & 0x7f);
  return Buffer.from(out);
}
function strField(fieldNo, s) {
  const b = Buffer.from(s, "utf8");
  return Buffer.concat([varint((fieldNo << 3) | 2), varint(b.length), b]);
}
// glyphs { stacks: fontstack { name=1, range=2 } }，無 glyphs。
function emptyGlyphPbf(name, range) {
  const fs = Buffer.concat([strField(1, name), strField(2, range)]);
  return Buffer.concat([varint((1 << 3) | 2), varint(fs.length), fs]);
}

let created = 0;
const stacks = readdirSync(FONTS_DIR, { withFileTypes: true }).filter((d) => d.isDirectory());
for (const stack of stacks) {
  const dir = join(FONTS_DIR, stack.name);
  for (let start = 0; start <= 65280; start += 256) {
    const range = `${start}-${start + 255}`;
    const f = join(dir, `${range}.pbf`);
    if (existsSync(f)) continue;
    writeFileSync(f, emptyGlyphPbf(stack.name, range));
    created++;
  }
}
console.log(`fontstacks: ${stacks.map((s) => s.name).join(", ")} | 補齊空範圍: ${created}`);
