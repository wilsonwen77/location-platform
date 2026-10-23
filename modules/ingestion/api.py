"""ingestion HTTP 邊界的純映射輔助（無 fastapi 依賴；供 api-host routes_observations 與測試重用）。

職責：把 ingestion domain 例外映射成契約 HTTP 狀態＋Problem.code，並把內部逐筆錯誤
{index,code,detail} 轉成契約 Problem 物件（ObservationBatchAccepted.item_errors 的每項）。
錯誤碼對齊凍結契約 packages/contracts/openapi/base.yaml 之回應與 Problem.code 樣式：
  - 封套驗證失敗（ValidationError）→ 400 VALIDATION_FAILED
  - 逾量（BatchTooLarge）→ 413 PAYLOAD_TOO_LARGE
  - 冪等衝突（IdempotencyConflict）→ 409 IDEMPOTENCY_PAYLOAD_MISMATCH（契約 Conflict x-error-codes）
注意：字典 §5.1 以『INGEST_IDEMPOTENCY_CONFLICT』描述，但凍結契約 Conflict 回應之碼為
IDEMPOTENCY_PAYLOAD_MISMATCH；以契約為準（T07C 對外碼）。
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from .domain import BatchTooLarge, IdempotencyConflict, ValidationError

# 對外 HTTP 錯誤碼（符合 Problem.code 樣式 ^[A-Z][A-Z0-9_]{2,63}$）。
HTTP_VALIDATION_FAILED = "VALIDATION_FAILED"
HTTP_PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
HTTP_IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_PAYLOAD_MISMATCH"
HTTP_SCOPE_DENIED = "TENANT_SCOPE_DENIED"
ITEM_ERROR_CODE = "OBSERVATION_INVALID"


def classify_http_error(exc: Exception) -> Optional[Tuple[int, str]]:
    """ingestion 例外 → (HTTP 狀態, Problem.code)；非 ingestion 例外回 None（交上層）。

    BatchTooLarge 是 ValidationError 子類，必須先判（否則會被 400 搶先）。
    """
    if isinstance(exc, BatchTooLarge):
        return (413, HTTP_PAYLOAD_TOO_LARGE)
    if isinstance(exc, IdempotencyConflict):
        return (409, HTTP_IDEMPOTENCY_CONFLICT)
    if isinstance(exc, ValidationError):
        return (400, HTTP_VALIDATION_FAILED)
    return None


def item_error_to_problem(err: Dict[str, Any], trace_id: str) -> Dict[str, Any]:
    """內部逐筆錯誤 {index,code,detail} → 契約 Problem（type/title/status/code/trace_id）。

    逐筆為批次內單筆未處理，status 用 422（Unprocessable）；instance 指向該筆索引。
    """
    code = err.get("code", ITEM_ERROR_CODE)
    problem: Dict[str, Any] = {
        "type": "about:blank",
        "title": code,
        "status": 422,
        "code": code,
        "trace_id": trace_id,
    }
    if err.get("detail"):
        problem["detail"] = str(err["detail"])
    if err.get("index") is not None:
        problem["instance"] = "#/observations/%s" % err["index"]
    return problem
