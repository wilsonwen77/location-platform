"""LC1 英文簡介影片 — 10 段旁白 TTS 生成（Microsoft Aria Neural）

輸出：audio/01-cold-open.mp3 ~ 10-cta.mp3 + 對應 .vtt 字幕
音檔規格：Aria neural US、-3% rate、+0% pitch
執行：python scripts/generate-tts.py
"""

import asyncio
import json
from pathlib import Path

import edge_tts

VOICE = "en-US-AriaNeural"
RATE = "-3%"
PITCH = "+0Hz"

OUT_DIR = Path(__file__).resolve().parent.parent / "audio"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# v2 腳本 10 段（冷開場無旁白、以純音效處理、不產語音）
SEGMENTS = [
    {
        "id": "01-cold-open",
        "text": "",
        "seconds": 4.0,
        "note": "冷開場、無旁白、純心跳+警報音效",
    },
    {
        "id": "02-hook",
        "text": "When every second counts, Taiwan needs one map — for every scenario.",
        "seconds": 8.0,
        "note": "Hook / Mission",
    },
    {
        "id": "03-five-scenarios",
        "text": "Earthquake. Air-raid. Typhoon. Civil-police link. Civil-military drills. One platform — five missions.",
        "seconds": 10.0,
        "note": "五場景快切",
    },
    {
        "id": "04-feature-3d",
        "text": "Real 3D buildings. Cinematic 85-degree camera.",
        "seconds": 5.0,
        "note": "Feature 1: 3D",
    },
    {
        "id": "05-feature-airspace",
        "text": "Live airspace. Every civilian flight, tracked in real time.",
        "seconds": 5.0,
        "note": "Feature 2: 民航追蹤",
    },
    {
        "id": "06-feature-navigation",
        "text": "Voice navigation — reroutes automatically when you leave the path.",
        "seconds": 5.0,
        "note": "Feature 3: 語音導航",
    },
    {
        "id": "07-feature-shelter",
        "text": "Every shelter — classified, indexed, instantly reachable.",
        "seconds": 5.0,
        "note": "Feature 4: 避難所",
    },
    {
        "id": "08-feature-fhir",
        "text": "FHIR R-four export — plug into any hospital, in one click.",
        "seconds": 6.0,
        "note": "Feature 5: FHIR",
    },
    {
        "id": "09-numbers",
        "text": "Five thousand nine hundred shelters. One hundred percent free. Open source, no ads, no tracking.",
        "seconds": 7.0,
        "note": "數字段",
    },
    {
        "id": "10-coming-next",
        "text": "Next — immersive street-view V-R.",
        "seconds": 3.0,
        "note": "下一部預告",
    },
    {
        "id": "11-cta",
        "text": "LC-1. One map, every scenario.",
        "seconds": 2.0,
        "note": "CTA 收尾",
    },
]


async def generate_one(seg: dict) -> dict:
    if not seg["text"]:
        print(f"[skip] {seg['id']}: cold-open 無旁白、略過")
        return {"id": seg["id"], "skipped": True, "seconds": seg["seconds"]}

    mp3_path = OUT_DIR / f"{seg['id']}.mp3"
    vtt_path = OUT_DIR / f"{seg['id']}.vtt"

    communicate = edge_tts.Communicate(
        seg["text"],
        voice=VOICE,
        rate=RATE,
        pitch=PITCH,
    )

    submaker = edge_tts.SubMaker()
    with open(mp3_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                submaker.feed(chunk)

    with open(vtt_path, "w", encoding="utf-8") as f:
        f.write(submaker.get_srt())  # edge-tts 7.x 回傳 SRT、改寫 header 當 VTT

    print(f"[ok]   {seg['id']}: {len(seg['text'])} chars → {mp3_path.name} + {vtt_path.name}")
    return {
        "id": seg["id"],
        "text": seg["text"],
        "seconds": seg["seconds"],
        "mp3": str(mp3_path),
        "vtt": str(vtt_path),
    }


async def main():
    print(f"=== LC1 intro video TTS ===")
    print(f"Voice: {VOICE} | Rate: {RATE} | Pitch: {PITCH}")
    print(f"Output: {OUT_DIR}\n")

    results = []
    for seg in SEGMENTS:
        r = await generate_one(seg)
        results.append(r)

    manifest = OUT_DIR / "manifest.json"
    with open(manifest, "w", encoding="utf-8") as f:
        json.dump({"voice": VOICE, "rate": RATE, "pitch": PITCH, "segments": results}, f, indent=2, ensure_ascii=False)

    total = sum(s["seconds"] for s in SEGMENTS)
    print(f"\n[done] {len(SEGMENTS)} segments | total planned: {total}s")
    print(f"[manifest] {manifest}")


if __name__ == "__main__":
    asyncio.run(main())
