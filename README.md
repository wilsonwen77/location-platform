# LC1 — Taiwan's Open Emergency Map

**One map, every scenario.**
From daily life to disaster. From evacuation to coordination.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Built in Taiwan](https://img.shields.io/badge/Built%20in-🇹🇼%20Taiwan-blue.svg)](#)
[![Open Source](https://img.shields.io/badge/Open-Source-success.svg)](#)

---

## 🎬 60-second Introduction

https://github.com/wilsonwen77/location-platform/raw/main/apps/intro-video/out/lc1-intro-v3-compressed.mp4

> *Click the file above to play. Voice-over by Microsoft Aria Neural (en-US). 1920×1080 · 68.7s · 17.2 MB.*

---

## What is LC1?

**LC1** is a free, open-source emergency map built for Taiwan — a country facing earthquakes, typhoons, air-raid drills and crisis coordination challenges every year.

Most Taiwan emergency data today is **scattered, outdated, or locked behind closed systems**. LC1 brings them together:

- 📊 **Open data** — Wikidata hospitals + government shelter datasets
- 🗺️ **Open map** — MapLibre GL + OpenMapTiles + self-hosted basemap
- 🔌 **Open API** — HL7 FHIR R4 Location resource + Bundle export
- 🆓 **100% free · 0 ads · 0 tracking · 0 lock-in**

Taiwan has **93,000+ emergency shelters** and **23 million people**. LC1 makes this data available in one place, in one standard.

---

## 🌟 Features

### Five Mission Scenarios

| Scenario | Why it matters |
|----------|----------------|
| 🌋 **Earthquake** | 2,300 earthquakes a year. First-90-second navigation to safety. |
| 🛡️ **Air-raid shelter** | 5,983 underground shelters indexed in Taoyuan alone. |
| 🌀 **Typhoon** | Real-time route rerouting when flooding closes roads. |
| 🚑 **Civil-police link** | FHIR R4 export plugs into any hospital's EMR system. |
| 🪖 **Civil-military drills** | Open API allows coordination with COP (Common Operational Picture) systems. |

### Five Live Technical Features

1. **🗺️ 3D buildings** — Cinematic 85° camera, 60 FPS WebGL, buildings fade out at distance
2. **🛩️ Live airspace** — Every civilian flight tracked in real time via OpenSky Network (`CAL123 · B773 · 38,000 ft`)
3. **🧭 Voice-guided navigation** — OSRM routing + auto-reroute when off-path + voice announcements (zh-TW / en)
4. **🛡️ Shelter intelligence** — Air-raid vs evacuation classification, capacity, distance, address
5. **💊 FHIR R4 interop** — One-click export to HL7 FHIR R4 Bundle for hospital / police / military systems

---

## 🚀 Quick Start

### Prerequisites
- Node.js ≥ 20 (see `.node-version`)
- Python ≥ 3.11 (see `.python-version`)

### Launch the web console (showcase only)

```bash
cd apps/web-console
npm install
npm run dev
# Opens at http://localhost:5281
```

Then click **"Open Emergency Map"** on the landing page.

### Build & preview

```bash
npm run build
npx vite preview --port 4173
# Opens at http://localhost:4173
```

### Reproduce the intro video

```bash
cd apps/intro-video
npm install
python scripts/generate-tts.py           # 10 narration segments (needs edge-tts)
node scripts/capture-ui.mjs              # 5 live UI screenshots (needs Chrome)
npx remotion render LC1Intro out/intro.mp4
```

---

## 🏗️ Architecture

```
apps/
├── web-console/         # React + Vite + MapLibre GL showcase UI
│   ├── src/showcase/    # Emergency Map (3D, shelters, airspace, routing, FHIR)
│   ├── src/community/   # Community landing page (bilingual)
│   └── src/enterprise/  # Enterprise landing page
├── intro-video/         # Remotion-based promo video generator
│   ├── src/scenes/      # 11 React scenes (Cold open → CTA)
│   ├── scripts/         # TTS + UI auto-capture
│   └── out/             # Rendered MP4
└── api/                 # Backend services (not in this release)
```

### Showcase-only disclosure

This repository contains **the public showcase layer** of LC1. The enterprise / government-grade backend (RBAC, SpiceDB authorization, PostgreSQL + PostGIS, real-time dispatch, HL7 FHIR egress gateway) is developed separately and **not in this public release**.

---

## 📊 Data Sources

All datasets are from **open, free, government-authorized sources**:

| Source | Content | License |
|--------|---------|---------|
| **Wikidata** | 2,000+ hospitals in Taiwan (coordinates, phone, address) | CC0 |
| **桃園市 Open Data (Taoyuan)** | 5,983 air-raid shelters | Government open data |
| **新北市 Open Data** | 578 shelters | Government open data |
| **OpenStreetMap** | Base roads, buildings, POI | ODbL |
| **OpenMapTiles** | Vector tile schema | BSD-3 |
| **OpenSky Network** | Civilian flight tracking | CC-BY-SA |

More cities (Taichung, Tainan, Kaohsiung) loading soon.

---

## 🗺️ Roadmap

- ✅ 2026-Q4: 3D buildings, shelter classification, FHIR R4 export
- ✅ 2026-Q4: Community page, bilingual (zh-TW / en)
- 🔄 2027-Q1: **Street-view VR reconnaissance** (Mapillary 360° panorama)
- 🔄 2027-Q1: Earthquake / typhoon real-time simulation overlays
- 📋 2027: Mobile app (React Native)
- 📋 2027: Full Taiwan coverage (6 metropolitan cities)

---

## 🤝 Contributing

LC1 is a **community-driven, open-source project**.

- 🐛 **Bug reports** — [GitHub Issues](https://github.com/wilsonwen77/location-platform/issues)
- 💡 **Feature requests** — welcome, open an issue first for discussion
- 🔧 **Pull requests** — small focused PRs preferred
- 🌐 **Translations** — help bring LC1 to more languages

### Red lines (please read)

LC1 handles emergency data that could be sensitive. Please:
- **No scraping of private citizen data** — only government-authorized open datasets
- **No destructive automation** — no bulk SMS, no mass alerting without human consent
- **No weaponization** — this is a civil defense tool, not an offensive system

---

## 📜 License

MIT License — see [LICENSE](LICENSE).

**TL;DR**: Free to use, modify, distribute (even commercially). Attribution appreciated but not required.

---

## 🙏 Acknowledgements

- **Government open data** teams at Taoyuan, New Taipei, and Taipei municipalities
- **OpenStreetMap contributors** worldwide
- **Wikidata community** for the hospital registry
- **OpenSky Network** for free civil aviation tracking
- **Microsoft Edge TTS** for free Neural voice synthesis
- **Remotion** for React-based video rendering
- **MapLibre GL** for open-source WebGL mapping

Built in 🇹🇼 **Taiwan**, for everyone who deserves safety information.

---

## 📬 Contact

Questions? Collaboration ideas? Open an [issue](https://github.com/wilsonwen77/location-platform/issues) — we read them all.

🌐 **Website**: https://lc1.360port.top (coming soon)
📘 **Documentation**: this README (expanding)

---

*Last updated: 2026-12-18 · v3 intro video published*
