"""PLATFORM-T08-WORKER 定位 worker 接線：消費觀測→estimate_position→persist_estimate_and_promote。

收 T08C 殘留 R-POSITIONS-WORKER-UNWIRED：adapter 落庫＋is_latest 切換與 application estimate_position 已於 T08C
以測試直呼承重，但無「消費觀測→算估算」的執行期迴圈。本模組補上該接線。

設計（Codex R1/R2 複審後）：
- 每 asset 為單位（非 asset+site）；site 一律取 assets.site_id（profile/落庫目標一致）。
- M2-A（Wilson 2026-10-24 拍板「asset home site 權威」）：只消費「觀測站＝asset home site」之觀測（o.site_id = a.site_id）；
  跨站觀測排除、不靜默改標（避免 A2 室內座標落 A1 撞 0013 複合 FK）。觀測站定位（M2-B）屬未來產品卡。
- M1 冪等＋序列化（Codex R2）：對每個 asset 先取 per-asset advisory xact lock（鍵同 adapter，hashtext(CAST(uuid)::text)），
  再「鎖內重讀 watermark＋gather」→算→persist；兩個並行 tick 會被鎖序列化，第二個取得鎖後重讀 watermark 已前進→無新觀測→
  不重複寫。needing/處理順序 ORDER BY asset_id，兩 tick 以同序取鎖→無死鎖。watermark「observed_at > 現有 latest estimated_at」
  → estimated_at 單調前進、分輪收斂。（同一時間戳晚到之更佳觀測不覆寫既有估算＝既定語意：晚到舊/同時資料不下修 latest。）
- M3 per-asset SAVEPOINT（begin_nested）：單一 asset 之 DB/領域失敗只回滾該 savepoint、不毀整輪，其餘續跑；skipped 記類名＋訊息。

不改對外行為/契約；只讀 assets/observations、寫 position_estimates（is_latest 切換由 adapter 單一交易＋每 asset 鎖承重）。
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from modules.positioning.adapters.sql import SqlPositionStore
from modules.positioning.application import NoActiveProfile, estimate_position
from modules.positioning.domain import NoUsableObservation, ValidationError

from .db import worker_context
from .safety_wiring import safety_wiring_enabled, wire_geofence_for_asset

# 候選觀測欄位（對齊 estimate_position._to_candidate 允許集；None 鍵省略）。
_OBS_COLS = ("id, source_type, observed_at, simulated, accuracy_m, latitude, longitude, "
             "floor_id, local_x, local_y, local_z")
DEFAULT_WINDOW_LIMIT = 50
# per-asset advisory xact lock 鍵：與 adapter persist_estimate_and_promote 一致（正規化 UUID 文字）。
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtext(CAST(:a AS uuid)::text))"
# watermark 子查詢（該 asset 現有 is_latest 估算 estimated_at；無則 epoch）。
_WM = ("COALESCE((SELECT pe.estimated_at FROM position_estimates pe "
       "WHERE pe.asset_id = CAST(:a AS uuid) AND pe.is_latest = true), 'epoch'::timestamptz)")


def _assets_needing_estimate(conn: Connection) -> List[Tuple[str, str]]:
    """回 [(asset_id, site_id)]（ORDER BY asset_id 定序避死鎖）：asset 有「本場域」觀測晚於現有 latest 估算。

    site 取 assets.site_id；只看 o.site_id = a.site_id（M2-A：asset home site 權威，跨站觀測不納入）。
    """
    rows = conn.execute(text(
        "SELECT a.id, a.site_id "
        "FROM assets a "
        "WHERE EXISTS ("
        "  SELECT 1 FROM observations o "
        "  WHERE o.asset_id = a.id AND o.site_id = a.site_id "
        "    AND o.observed_at > COALESCE("
        "      (SELECT pe.estimated_at FROM position_estimates pe "
        "       WHERE pe.asset_id = a.id AND pe.is_latest = true), 'epoch'::timestamptz)) "
        "ORDER BY a.id"
    )).fetchall()
    return [(str(r[0]), str(r[1])) for r in rows]


def _gather_new_observations(conn: Connection, asset_id: str, site_id: str, limit: int) -> List[Dict[str, Any]]:
    """取該 asset「本場域（site_id=asset home site）且晚於現有 latest 估算」之新觀測候選（None 省略；DESC+id tie-break）。

    須於已持有該 asset advisory lock 的交易內呼叫（watermark 在鎖內重讀，確保並行序列化）。
    """
    rows = conn.execute(text(
        "SELECT " + _OBS_COLS + " FROM observations "
        "WHERE asset_id = CAST(:a AS uuid) AND site_id = CAST(:s AS uuid) "
        "  AND observed_at > " + _WM + " "
        "ORDER BY observed_at DESC, id DESC LIMIT :lim"),
        {"a": asset_id, "s": site_id, "lim": limit},
    ).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        d: Dict[str, Any] = {
            "id": str(r[0]), "source_type": r[1],
            "observed_at": r[2].isoformat() if r[2] is not None else None,
            "simulated": bool(r[3]),
        }
        if r[4] is not None:
            d["accuracy_m"] = float(r[4])
        if r[5] is not None:
            d["latitude"] = float(r[5])
        if r[6] is not None:
            d["longitude"] = float(r[6])
        if r[7] is not None:
            d["floor_id"] = str(r[7])
        if r[8] is not None:
            d["local_x"] = float(r[8])
        if r[9] is not None:
            d["local_y"] = float(r[9])
        if r[10] is not None:
            d["local_z"] = float(r[10])
        out.append(d)
    return out


def run_tick(conn: Connection, now_iso: str, window_limit: int = DEFAULT_WINDOW_LIMIT) -> Dict[str, Any]:
    """對目前情境租戶跑一輪估算。回 {processed, skipped:[{asset_id,reason,detail}]}。須在 worker_context 交易內呼叫。

    每 asset：先取 advisory xact lock（序列化並行 tick）→鎖內重讀 watermark＋gather→估算→persist，全在一個 SAVEPOINT 內。
    """
    store = SqlPositionStore(conn)
    processed = 0
    skipped: List[Dict[str, str]] = []
    for asset_id, site_id in _assets_needing_estimate(conn):
        sp = conn.begin_nested()  # SAVEPOINT：隔離單一 asset 之失敗（Codex R1 M3）
        try:
            # M1：先取 per-asset 鎖序列化並行 tick，再「鎖內」重讀 watermark＋gather（確保第二個 tick 看到前者已前進之 watermark）。
            conn.execute(text(_LOCK_SQL), {"a": asset_id})
            observations = _gather_new_observations(conn, asset_id, site_id, window_limit)
            if not observations:
                sp.rollback()  # 已被另一並行 tick 處理（或無本場域新觀測）→無事可做
                continue
            result = estimate_position(store, asset_id, site_id, observations, now_iso)
            store.persist_estimate_and_promote(result.estimate)
            # PLATFORM-LIVE-WIRING-DEV：位置更新→自動產圍籬事件（復用既有評估）。旗標 gate、預設 off（正式啟用紅線）。
            # 以子 SAVEPOINT 隔離：接線失敗只回滾接線、不丟已落地估算（估算為主、事件為衍生）。
            if safety_wiring_enabled():
                wsp = conn.begin_nested()
                try:
                    wire_geofence_for_asset(conn, asset_id, site_id, now_iso)
                    wsp.commit()
                except Exception as wexc:  # noqa: BLE001
                    wsp.rollback()
                    skipped.append({"asset_id": asset_id, "reason": "safety_wiring:" + type(wexc).__name__,
                                    "detail": str(wexc)[:200]})
            sp.commit()
            processed += 1
        except (NoActiveProfile, NoUsableObservation, ValidationError) as exc:
            sp.rollback()
            skipped.append({"asset_id": asset_id, "reason": type(exc).__name__, "detail": str(exc)[:200]})
        except Exception:
            sp.rollback()
            raise
    return {"processed": processed, "skipped": skipped}


def run_tick_for_tenant(engine: Engine, installation_id: str, tenant_id: str, now_iso: str,
                        window_limit: int = DEFAULT_WINDOW_LIMIT) -> Dict[str, Any]:
    """開 worker 系統情境（app_worker＋租戶）跑一輪 tick。排程端逐租戶呼叫此函式。"""
    with worker_context(engine, installation_id, tenant_id) as conn:
        return run_tick(conn, now_iso, window_limit)
