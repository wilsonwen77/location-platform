"""PLATFORM-LIVE-WIRING-DEV：定位 tick → 安全事件自動觸發 的薄接線（worker 側）。

frozen intent sha256: 8666df6fff45dc5f9591a5192501bebba6eb54f5c44328387879466770230617

職責：asset 新位置估算落地後，呼叫**既有** modules.safety.application.evaluate_asset_geofence
（圍籬狀態機、僅在真實進/出/久待轉移時回決策），把回傳的事件決策以既有 build_event＋
SqlSafetyStore.insert_open_event 落成 safety_events。不自撰事件決策邏輯、不改既有評估簽章/契約。

去敏：事件只帶 subject_ref(=asset_id)/zone_id/floor_id/time；不含原始座標。
冪等：event_id/dedupe_key 以 uuid5(asset,event_type,zone,occurred_at) 確定性產生；同事件重入→
      open-dedupe(23505)→DuplicateOpenEvent→視為已存在（不重複）。圍籬狀態機本身亦防跨 tick 重發。
device_id：safety_events.device_id 為 NOT NULL FK；本 asset 事件取「產生本估算之來源觀測中最新一筆」之
      device_id（確定性：observed_at DESC, device_id）。無室內座標(floor/local 任一空)或無來源 device→不評估。

🔴 正式啟用紅線（施工/部署分離）：預設 off；僅當環境變數 LOC_ENABLE_SAFETY_WIRING=1 才接線。
   在 production 對真實定位流啟用＝部署，須 Wilson「正式啟用」另授權；dev/測試以旗標開啟驗證。
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime
from typing import Any, Dict, List

from sqlalchemy import text
from sqlalchemy.engine import Connection

from modules.safety.adapters.sql import SqlSafetyStore
from modules.safety.api import DuplicateOpenEvent
from modules.safety.application import evaluate_asset_geofence
from modules.safety.domain import build_geofence_event

SAFETY_WIRING_FLAG = "LOC_ENABLE_SAFETY_WIRING"
# 確定性命名空間（固定；供 uuid5 產穩定 event_id/dedupe_key）。
_NS = uuid.UUID("7f3a1c2e-0000-5000-8000-5afe1ca11111")
_RULE_VERSION = "geofence-v1"


def safety_wiring_enabled() -> bool:
    """正式啟用紅線：預設 off；僅 LOC_ENABLE_SAFETY_WIRING=1 開啟。"""
    return os.environ.get(SAFETY_WIRING_FLAG) == "1"


def _parse_now(now_iso: str) -> datetime:
    return datetime.fromisoformat(now_iso.replace("Z", "+00:00"))


def wire_geofence_for_asset(conn: Connection, asset_id: str, site_id: str, now_iso: str) -> List[Dict[str, Any]]:
    """由該 asset 最新估算接線評估圍籬並落事件。回已落地事件 [{event_id,event_type,zone_id}]。

    須在 worker_context 交易、該 asset 已持 advisory lock（run_tick 中）之下呼叫。只讀 position_estimates/observations，
    寫 safety_events／geofence_zone_state（後者由 evaluate_asset_geofence 內部承重）。
    """
    row = conn.execute(text(
        "SELECT floor_id, local_x, local_y, source_observation_ids "
        "FROM position_estimates WHERE asset_id = CAST(:a AS uuid) AND is_latest = true"
    ), {"a": asset_id}).first()
    if row is None or row.floor_id is None or row.local_x is None or row.local_y is None:
        return []  # 無室內樓層/本地座標 → 無圍籬評估（GPS-only 等）
    src_ids = list(row.source_observation_ids or [])
    if not src_ids:
        return []
    dev = conn.execute(text(
        "SELECT device_id FROM observations WHERE id = ANY(CAST(:ids AS uuid[])) "
        "ORDER BY observed_at DESC, device_id LIMIT 1"
    ), {"ids": src_ids}).scalar()
    if dev is None:
        return []

    store = SqlSafetyStore(conn)
    now = _parse_now(now_iso)
    decisions = evaluate_asset_geofence(
        store, asset_id=asset_id, site_id=site_id, floor_id=str(row.floor_id),
        local_x=float(row.local_x), local_y=float(row.local_y), now=now,
    )
    produced: List[Dict[str, Any]] = []
    for d in decisions:
        occurred = d["occurred_at"]
        zone = d.get("zone_id")
        eid = str(uuid.uuid5(_NS, "%s:%s:%s:%s" % (asset_id, d["event_type"], zone, occurred)))
        event = build_geofence_event(
            d["event_type"], str(dev), eid, occurred, _RULE_VERSION, eid,
            asset_id=asset_id, floor_id=str(row.floor_id), zone_id=zone,
        )
        try:
            store.insert_open_event(event)
            produced.append({"event_id": eid, "event_type": d["event_type"], "zone_id": zone})
        except DuplicateOpenEvent:
            pass  # 冪等：同事件已落地（重入/並行），不重複
    return produced
