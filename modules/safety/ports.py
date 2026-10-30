"""safety 對外 port 介面（PLATFORM-T09B slice 2/3）。

跨模組一律經此 port；不直接讀別模組的表。tenant/site 由情境＋RLS 決定（真機於 adapters/sql）。
本 port 包含事件建立、查詢、人工處理與情境範圍判定；不含對外發送或升級通知（紅線）。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Protocol, Tuple

from .domain import SafetyEvent


class SafetyEventStore(Protocol):
    def has_capability(self, principal_id: str, capability_code: str,
                       site_id: Optional[str]) -> bool:
        """在事件站點範圍內做 fail-closed capability 檢查。"""
        ...

    def event_site_id(self, event_id: str) -> Optional[str]:
        """回事件所屬站點；不存在或不在情境時回 None。"""
        ...

    def sos_trigger_authorized(self, principal_id: str, device_id: str, trigger_source: str) -> bool:
        """人員是否同時具有 SOS 能力、有效人裝授權與來源所需的 verified 裝置能力。"""
        ...

    def device_in_scope(self, device_id: str) -> bool:
        """device 是否在當前 RLS 情境（租戶＋site scope）內；否→route 回 403（契約 Forbidden）。"""
        ...

    def site_in_scope(self, site_id: str) -> bool:
        """site 是否在當前 RLS 情境內；列表以 site_id 過濾時用；否→403。"""
        ...

    def asset_in_scope(self, asset_id: str) -> bool:
        """asset 之 site 是否在當前 site 情境內；建立事件時與 device 同受 site-scope；否→403。"""
        ...

    def floor_in_scope(self, floor_id: str) -> bool:
        """floor 之 site 是否在當前 site 情境內；建立事件綁樓層時同受 site-scope；否→403。"""
        ...

    def zone_in_scope(self, zone_id: str) -> bool:
        """zone 之 site 是否在當前 site 情境內；建立事件綁區域時同受 site-scope；否→403。"""
        ...

    def zone_containing(self, site_id: str, floor_id: str,
                        local_x: float, local_y: float) -> Optional[str]:
        """圍籬命中（PLATFORM-GEOFENCE-DWELL-EVENTS）：以 DB PostGIS ST_Contains 於 RLS＋site-scope 情境內，
        回該樓層內「包含此本地座標點」且優先權最高的 zone_id；無命中→None。讀 facilities、不直寫他表。"""
        ...

    def get_geofence_state(self, asset_id: str):
        """載入 asset 的圍籬狀態機（geofence_zone_state）；無則回 None（呼叫端以初始狀態處理）。回 domain GeofenceState。"""
        ...

    def get_geofence_state_for_update(self, asset_id: str):
        """同 get_geofence_state，但先取 per-asset advisory xact lock＋對既有列 FOR UPDATE，序列化並行評估。"""
        ...

    def save_geofence_state(self, asset_id: str, state) -> None:
        """落庫/更新 asset 圍籬狀態（upsert；tenant 取情境、不採信 body；aggregate_version 遞增）。"""
        ...

    def zone_dwell_params(self, zone_id: str):
        """回 zone 的 (entry_dwell_sec, exit_dwell_sec)（zones(0013) 去抖動門檻）；查無→None。"""
        ...

    def asset_site_id(self, asset_id: str) -> Optional[str]:
        """回 asset 實際 site_id（RLS＋site-scope 內）；供核對輸入 site 與 asset 一致，否則 403。"""
        ...

    def geofence_stay_too_long_sec(self, site_id: str) -> Optional[float]:
        """久待門檻（safety_rule_profiles 規則參數）；site-scoped 覆寫 tenant；查無→None（不產 dwell）。"""
        ...

    def asset_is_person(self, asset_id: str) -> bool:
        """asset 是否為 person 型且在當前 site 情境內（人員調度僅對 person）。"""
        ...

    def get_dispatch_state_for_update(self, asset_id: str):
        """載入人員調度狀態並序列化並行（advisory lock＋FOR UPDATE）；無則 None。回 DispatchState。"""
        ...

    def save_dispatch_state(self, asset_id: str, status: str, since) -> None:
        """upsert 人員調度狀態（tenant 取情境、aggregate_version 遞增、purpose 固定 dispatch_safety）。"""
        ...

    def insert_open_event(self, event: SafetyEvent, *,
                          evidence_summary: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """落庫一筆 open 安全事件（INSERT safety_events；status 由 schema 預設 open）。

        installation_id/tenant_id 一律取 app.current_installation()/current_tenant()，不採信 body。
        evidence_summary（jsonb）承載 simulated 等旗標（0005 無 simulated 欄）。
        回落地後的列（含 server_received_at、aggregate_version）。open-dedupe（23505）命中→領域衝突例外，
        由 application 依 SAFE-SOS-001/002 決定冪等重放（同 payload_hash 回原 receipt）或 409（異 payload_hash）。
        """
        ...

    def list_events(self, *, site_id: Optional[str], event_type: Optional[str],
                    status: Optional[str], cursor: Optional[Tuple[str, str]],
                    page_size: int) -> List[Dict[str, Any]]:
        """列出當前情境（RLS＋site-scope）內的安全事件，新到舊；可選 site_id/event_type/status 過濾、keyset 游標。

        回最多 page_size+1 列（多出一列供上層判定是否還有下一頁）。cursor＝(server_received_at, id)。
        """
        ...

    def get_event(self, event_id: str) -> Optional[Dict[str, Any]]:
        """取單一事件詳情（RLS 內）；不存在或不在情境→None（route 回 404）。回含 evidence_summary 的 dict。"""
        ...

    def find_open_by_dedupe(self, event_type: str, dedupe_key: str) -> Optional[Dict[str, Any]]:
        """找當前情境（RLS＋site-scope）內同 (event_type, dedupe_key) 之未結事件（open/ack/in_progress）。

        供 SOS 冪等比對（SAFE-SOS-001/002）：回含 evidence_summary（存 payload_hash/server_receipt_id/simulated）的
        dict，或 None。"""
        ...

    def apply_event_action(self, *, event_id: str, action: str, expected_version: int,
                           actor_id: str, reason_code: str, note: str,
                           classification: Optional[str], idempotency_key: str,
                           request_hash: str) -> Dict[str, Any]:
        """以列鎖＋aggregate version 原子套用人工處理動作並寫 append-only 歷史。"""
        ...
