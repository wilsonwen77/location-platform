"""integration 應用層用例（PLATFORM-FHIR-EGRESS-GATEWAY phase1）。

對外用例：produce_safety_flag —— 原生 safety 事件（去敏投影）→ 合法 FHIR R4 Flag，受 consent gate（fail-closed）＋
去敏/遮罩閘（map_event_to_flag 內含）把關；產出後再跑結構＋profile 驗證器，未過不回。

紅線（Contract B）：未同意不出；絕不外送原始座標/真名。實際對外 HTTP 發送＝live 接線（另卡），本層只產合法 Flag＋閘。
"""
from __future__ import annotations

from typing import Any, Dict

from .api import ConsentRequired
from .fhir_flag import ValidationError, map_event_to_flag, validate_flag
from .ports import EgressConsentStore

EGRESS_SCOPE_SAFETY_FLAG = "safety_flag"


def produce_safety_flag(consent_store: EgressConsentStore, event: Dict[str, Any], *,
                        scope: str = EGRESS_SCOPE_SAFETY_FLAG) -> Dict[str, Any]:
    """產出一筆對外 FHIR R4 Flag。流程（fail-closed）：
    1. consent gate：當前租戶對 scope 無 active 同意 → ConsentRequired（403）、不產出。
    2. map_event_to_flag：對映碼＋去敏/遮罩閘（夾帶座標/真名 → PiiLeakBlocked；無對映 → MappingUnavailable）。
    3. 結構＋profile 驗證器：未過 → ValidationError（不回殘缺 Flag）。
    """
    if not consent_store.egress_consent_active(scope):
        raise ConsentRequired("租戶未同意對外輸出（scope=%s）；fail-closed 不產出" % scope)
    flag = map_event_to_flag(event)
    errs = validate_flag(flag)
    if errs:
        raise ValidationError("產出 Flag 未通過結構/profile 驗證: %s" % errs)
    return flag
