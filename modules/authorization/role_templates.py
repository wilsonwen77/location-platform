"""六套客戶角色快選。範本是複製起點，不是執行期授權真相。"""
from __future__ import annotations

ROLE_TEMPLATES = {
    "tenant_admin": {
        "version": 2, "name": "客戶總管理員",
        "plain_description": "管理自己客戶的帳號、角色、場域與一般營運功能。",
        "capabilities": [
            "authorization.role.read", "authorization.role.manage",
            "authorization.role.approve", "authorization.role.activate",
            "authorization.role.assign", "facilities.building.read",
            "facilities.building.manage", "assets.asset.read", "assets.asset.manage",
            "safety.event.read", "safety.event.acknowledge", "safety.event.start_response",
            "safety.event.resolve", "inventory.session.manage", "handover.record.manage",
            "configuration.setting.read", "configuration.setting.propose",
            "audit.event.read", "quota.usage.read", "safety.sos.trigger_self",
        ],
        "limitations": ["不能改中央值", "不能提高自己的額度", "不能自行授予臨床資格", "R3 不可跳過第二人覆核"],
    },
    "site_manager": {
        "version": 2, "name": "場域管理員",
        "plain_description": "管理被授權站點內的人員、資產、設備與場域設定。",
        "capabilities": [
            "authorization.role.read", "authorization.role.manage", "authorization.role.assign",
            "facilities.building.read", "facilities.building.manage",
            "assets.asset.read", "assets.asset.manage", "safety.event.read",
            "safety.event.acknowledge", "safety.event.start_response", "safety.event.resolve",
            "inventory.session.manage", "handover.record.manage", "configuration.setting.read",
            "configuration.setting.propose", "audit.event.read", "safety.sos.trigger_self",
        ],
        "limitations": ["只限指定站點", "不得授予客戶總管理員", "不得跨租戶"],
    },
    "shift_lead": {
        "version": 2, "name": "班別主管",
        "plain_description": "負責當班警報、清點、交接、差異覆核與工作分派。",
        "capabilities": [
            "facilities.building.read", "assets.asset.read", "safety.event.read",
            "safety.event.acknowledge", "safety.event.start_response", "safety.event.resolve",
            "inventory.session.manage", "inventory.discrepancy.review", "handover.record.manage",
            "safety.sos.trigger_self",
        ],
        "limitations": ["不管理帳號", "不修改核心設定", "不做需要專業資格的最終確認"],
    },
    "operator": {
        "version": 2, "name": "現場操作員",
        "plain_description": "執行被指派的查找、掃碼、綁定、清點、交接與警報處理。",
        "capabilities": [
            "facilities.building.read", "assets.asset.read", "safety.event.read",
            "safety.event.acknowledge", "safety.event.start_response",
            "inventory.session.execute", "handover.record.execute", "safety.sos.trigger_self",
        ],
        "limitations": ["只處理被指派範圍", "不做高風險最終覆核", "不管理角色"],
    },
    "auditor_viewer": {
        "version": 2, "name": "稽核／唯讀人員",
        "plain_description": "在核准範圍內查看資料、報表、設定版本與稽核紀錄。",
        "capabilities": [
            "authorization.role.read", "facilities.building.read", "assets.asset.read",
            "safety.event.read", "configuration.setting.read", "audit.event.read",
            "quota.usage.read",
        ],
        "limitations": ["不能修改資料", "匯出仍需理由、遮罩與數量限制"],
    },
    "restricted_external": {
        "version": 2, "name": "受限外部人員",
        "plain_description": "承包商、協作者或家屬的起始範本；預設沒有資料能力。",
        "capabilities": [],
        "limitations": ["預設拒絕", "必須另有指定對象、目的、範圍與期限的 AccessGrant"],
    },
}
