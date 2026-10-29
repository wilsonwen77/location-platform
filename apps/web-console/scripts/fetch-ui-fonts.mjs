#!/usr/bin/env node
// 下載科技感 UI 字型的 latin 子集 woff2 到 public/fonts-ui/（自架、離線/主權可用）。
// 對齊自架底圖/glyph 策略：不在正式環境依賴 Google Fonts CDN。
// 用法：node scripts/fetch-ui-fonts.mjs  （需可連 fonts.googleapis.com；離線環境改由他處帶入 woff2）
import { writeFileSync, mkdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const OUT = join(ROOT, "public", "fonts-ui");
const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36";
const SPECS = [
  ["Orbitron:wght@600;800", "orbitron"],
  ["Rajdhani:wght@500;600;700", "rajdhani"],
  ["Share+Tech+Mono", "sharetechmono"],
];

mkdirSync(OUT, { recursive: true });
for (const [q, slug] of SPECS) {
  const css = await fetch(`https://fonts.googleapis.com/css2?family=${q}&display=swap`, { headers: { "User-Agent": UA } }).then((r) => r.text());
  for (const b of css.split("@font-face").slice(1)) {
    const ur = b.match(/unicode-range:\s*([^;]+);/)?.[1] || "";
    if (!ur.includes("U+0000-00FF")) continue; // 只取 latin 基本子集
    const weight = b.match(/font-weight:\s*(\d+)/)?.[1] || "400";
    const url = b.match(/src:\s*url\(([^)]+)\)/)?.[1];
    if (!url) continue;
    const buf = Buffer.from(await fetch(url, { headers: { "User-Agent": UA } }).then((r) => r.arrayBuffer()));
    writeFileSync(join(OUT, `${slug}-${weight}.woff2`), buf);
    console.log("ok", `${slug}-${weight}.woff2`, buf.length);
  }
}
console.log("完成。@font-face 宣告在 src/styles.css 頂部。");
