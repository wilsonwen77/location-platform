"""inventory HTTP 契約輔助。

真正的資料庫路由仍由 API host 子施工卡接入；本檔先固定錯誤碼與輸入邊界，避免各路由各自解讀。
"""
from . import domain


def error_code(exc: Exception) -> str:
    mapping = {
        domain.InventoryScopeEmptyConfirmationRequired: "INVENTORY_SCOPE_EMPTY_CONFIRMATION_REQUIRED",
        domain.InventoryCutoffInFuture: "INVENTORY_CUTOFF_IN_FUTURE",
        domain.InventoryAlreadyRunning: "INVENTORY_ALREADY_RUNNING",
        domain.InventoryItemsPending: "INVENTORY_ITEMS_PENDING",
        domain.HumanConfirmationRequired: "HUMAN_CONFIRMATION_REQUIRED",
        domain.InvalidTransition: "INVALID_TRANSITION",
        domain.ValidationError: "VALIDATION_FAILED",
    }
    return next((code for kind, code in mapping.items() if isinstance(exc, kind)), "INVENTORY_OPERATION_FAILED")
