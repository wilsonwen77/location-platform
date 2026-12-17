// 用 puppeteer 自動開 LC1 preview、切英文、進地圖、切不同 toggle、截多張 1920x1080 PNG
// 執行：node scripts/capture-ui.mjs
import puppeteer from "puppeteer";
import { mkdirSync } from "fs";
import { fileURLToPath } from "url";
import { dirname, resolve } from "path";

const __dirname = dirname(fileURLToPath(import.meta.url));
const OUT_DIR = resolve(__dirname, "..", "public", "screenshots");
mkdirSync(OUT_DIR, { recursive: true });

const BASE = "http://localhost:4173";

async function main() {
  const browser = await puppeteer.launch({
    headless: "new",
    defaultViewport: { width: 1920, height: 1080, deviceScaleFactor: 1 },
    args: ["--no-sandbox", "--disable-dev-shm-usage"],
  });

  const page = await browser.newPage();
  page.on("console", (msg) => {
    if (msg.type() === "error") console.log("[browser error]", msg.text());
  });

  console.log(`[step 1/8] Navigate to ${BASE}`);
  await page.goto(BASE, { waitUntil: "networkidle2", timeout: 30000 });
  await new Promise((r) => setTimeout(r, 1500));

  console.log("[step 2/8] Switch locale to English");
  await page.select("select", "en");
  await new Promise((r) => setTimeout(r, 800));

  console.log("[step 3/8] Click Open Emergency Map");
  const buttons = await page.$$("button");
  for (const b of buttons) {
    const text = await (await b.getProperty("textContent")).jsonValue();
    if (typeof text === "string" && text.includes("Emergency Map")) {
      await b.click();
      break;
    }
  }
  await new Promise((r) => setTimeout(r, 7000)); // wait for maplibre tiles

  console.log("[step 4/8] Capture: 3D map default view");
  await page.screenshot({ path: `${OUT_DIR}/01-map-3d-default.png`, type: "png" });

  console.log("[step 5/8] Capture: Shelter tab");
  const shelterBtns = await page.$$("button");
  for (const b of shelterBtns) {
    const text = await (await b.getProperty("textContent")).jsonValue();
    if (typeof text === "string" && text.includes("Shelter") && !text.includes("Air")) {
      try { await b.click(); } catch {}
      break;
    }
  }
  await new Promise((r) => setTimeout(r, 2000));
  await page.screenshot({ path: `${OUT_DIR}/02-shelter-tab.png`, type: "png" });

  console.log("[step 6/8] Capture: Medical tab");
  const medBtns = await page.$$("button");
  for (const b of medBtns) {
    const text = await (await b.getProperty("textContent")).jsonValue();
    if (typeof text === "string" && text.includes("Medical")) {
      try { await b.click(); } catch {}
      break;
    }
  }
  await new Promise((r) => setTimeout(r, 2000));
  await page.screenshot({ path: `${OUT_DIR}/03-medical-tab.png`, type: "png" });

  console.log("[step 7/8] Capture: All tab + zoom in (double-click center)");
  const allBtns = await page.$$("button");
  for (const b of allBtns) {
    const text = await (await b.getProperty("textContent")).jsonValue();
    if (typeof text === "string" && /^[\s\S]*All[\s\S]*$/.test(text) && text.length < 20) {
      try { await b.click(); } catch {}
      break;
    }
  }
  await new Promise((r) => setTimeout(r, 1500));
  // zoom in via scroll
  await page.mouse.move(960, 540);
  await page.mouse.wheel({ deltaY: -400 });
  await new Promise((r) => setTimeout(r, 2500));
  await page.screenshot({ path: `${OUT_DIR}/04-map-zoomed.png`, type: "png" });

  console.log("[step 8/8] Capture: tilt camera");
  await page.keyboard.down("Control");
  await page.mouse.move(960, 540);
  await page.mouse.down();
  await page.mouse.move(960, 800, { steps: 10 });
  await page.mouse.up();
  await page.keyboard.up("Control");
  await new Promise((r) => setTimeout(r, 2000));
  await page.screenshot({ path: `${OUT_DIR}/05-map-tilted.png`, type: "png" });

  await browser.close();
  console.log(`[done] 5 screenshots saved to ${OUT_DIR}`);
}

main().catch((e) => {
  console.error("[fatal]", e);
  process.exit(1);
});
