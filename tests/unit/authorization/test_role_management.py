#!/usr/bin/env python3
"""角色管理 application/domain 的集中測試（pytest + script 兩用）。

T-DEBT-04（2026-11-04）：
原本頂層 `raise SystemExit` 讓 `pytest tests/unit/` 全套 INTERNALERROR。
把 script 邏輯整段 indent 進 `_run_all_checks()`，pytest 用一個 wrapper test 收它，
script 跑法保留在 `if __name__ == "__main__":` 區塊。被測邏輯一行未動。
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

_passed = 0
_failed = 0


def check(name, condition):
    global _passed, _failed
    if condition:
        _passed += 1
        print("PASS:", name)
    else:
        _failed += 1
        print("FAIL:", name)


def _run_all_checks() -> int:
    """執行全部 check、回傳失敗數。pytest 與 script 共用。"""
    global _passed, _failed
    _passed = 0
    _failed = 0

    try:
        from modules.authorization import role_application as app
        from modules.authorization import role_domain as domain
        from modules.authorization.role_templates import ROLE_TEMPLATES
        imported = True
    except (ImportError, ModuleNotFoundError):
        imported = False

    check("role modules exist", imported)

    if imported:
        expected = {
            "tenant_admin", "site_manager", "shift_lead", "operator",
            "auditor_viewer", "restricted_external",
        }
        check("exactly six stable templates", set(ROLE_TEMPLATES) == expected)
        check("all templates use immutable version 2", all(t["version"] == 2 for t in ROLE_TEMPLATES.values()))
        check("four operational templates include SOS self trigger", all(
            "safety.sos.trigger_self" in ROLE_TEMPLATES[code]["capabilities"]
            for code in ("tenant_admin", "site_manager", "shift_lead", "operator")))
        check("restricted external defaults deny", ROLE_TEMPLATES["restricted_external"]["capabilities"] == [])
        check("templates contain plain help", all(t["plain_description"] for t in ROLE_TEMPLATES.values()))

        tenant = "10000000-0000-0000-0000-000000000001"
        other_tenant = "20000000-0000-0000-0000-000000000002"
        actor = "a0000000-0000-0000-0000-000000000001"
        approver = "a0000000-0000-0000-0000-000000000002"
        site = "50000000-0000-0000-0000-000000000001"

        class Repo:
            def __init__(self):
                self.revisions = {}
                self.active = {}
                self.events = []
                self.actor_caps = {
                    actor: {"authorization.role.read", "authorization.role.manage",
                            "authorization.role.approve", "authorization.role.activate",
                            "authorization.role.assign", "facilities.building.read",
                            "facilities.building.manage"},
                    approver: {"authorization.role.read", "authorization.role.approve"},
                }

            def has_capability(self, principal_id, capability_code, site_id):
                return capability_code in self.actor_caps.get(principal_id, set())

            def capabilities_for_principal(self, principal_id, site_id):
                return set(self.actor_caps.get(principal_id, set()))

            def list_templates(self):
                return [{"code": k, "version": v["version"],
                         "name": v["name"], "plain_description": v["plain_description"],
                         "capabilities": list(v["capabilities"]), "limitations": list(v["limitations"])}
                        for k, v in ROLE_TEMPLATES.items()]

            def create_revision(self, values, idempotency_key, request_hash):
                rid = "90000000-0000-0000-0000-%012d" % (len(self.revisions) + 1)
                row = dict(values, id=rid, status="DRAFT", row_version=1,
                           request_hash=request_hash, proposed_by=values["actor_id"], approved_by=None)
                self.revisions[rid] = row
                return row

            def get_revision(self, revision_id):
                return self.revisions.get(revision_id)

            def active_capabilities(self, role_code):
                return set(self.active.get(role_code, []))

            def affected_users(self, role_code):
                return 2

            def save_preview(self, revision_id, status):
                self.revisions[revision_id]["status"] = status
                self.revisions[revision_id]["row_version"] += 1
                return self.revisions[revision_id]

            def approve_revision(self, revision_id, approver_id, content_hash, reason):
                row = self.revisions[revision_id]
                row["status"] = "APPROVED"
                row["approved_by"] = approver_id
                row["row_version"] += 1
                return row

            def activate_revision(self, revision_id, actor_id, expected_version):
                row = self.revisions[revision_id]
                if row["row_version"] != expected_version:
                    raise domain.VersionConflict("stale")
                row["status"] = "ACTIVE"
                row["row_version"] += 1
                self.active[row["role_code"]] = row["capabilities"]
                self.events.append(("activate", revision_id, actor_id))
                return row

        repo = Repo()
        templates = app.list_templates(repo, principal_id=actor, site_id=site)
        check("list returns six", len(templates["items"]) == 6)

        base = {
            "tenant_id": tenant,
            "role_code": "warehouse_manager",
            "template_code": "site_manager",
            "reason": "建立倉庫管理角色",
            "capabilities": ["facilities.building.read"],
            "scope": {"type": "site", "id": site},
        }
        revision = app.create_revision(repo, principal_id=actor, current_tenant_id=tenant,
                                       body=base, idempotency_key="0123456789abcdef")
        check("draft created immutable hash", revision["status"] == "DRAFT" and len(revision["content_hash"]) == 64)

        try:
            app.create_revision(repo, principal_id=actor, current_tenant_id=tenant,
                                body=dict(base, tenant_id=other_tenant), idempotency_key="fedcba9876543210")
            check("cross tenant denied", False)
        except domain.ScopeDenied:
            check("cross tenant denied", True)

        try:
            app.create_revision(repo, principal_id=actor, current_tenant_id=tenant,
                                body=dict(base, capabilities=["quota.limit.manage"]),
                                idempotency_key="abcdefghijklmnop")
            check("cannot delegate absent capability", False)
        except domain.PermissionDenied:
            check("cannot delegate absent capability", True)

        preview = app.preview_revision(repo, principal_id=actor, revision_id=revision["id"])
        check("capability addition needs approval", preview["status"] == "PENDING_APPROVAL")
        check("preview includes impact", preview["added_capabilities"] == ["facilities.building.read"] and preview["affected_users"] == 2)

        try:
            app.approve_revision(repo, principal_id=actor, revision_id=revision["id"],
                                 content_hash=revision["content_hash"], reason="同意升權")
            check("proposer cannot self approve", False)
        except domain.SeparationOfDutyViolation:
            check("proposer cannot self approve", True)

        approved = app.approve_revision(repo, principal_id=approver, revision_id=revision["id"],
                                        content_hash=revision["content_hash"], reason="第二人確認升權")
        check("different human approves exact hash", approved["status"] == "APPROVED")
        try:
            app.activate_revision(repo, principal_id=actor, revision_id=revision["id"], if_match='"1"')
            check("stale If-Match denied", False)
        except domain.VersionConflict:
            check("stale If-Match denied", True)
        active = app.activate_revision(repo, principal_id=actor, revision_id=revision["id"],
                                       if_match='"%d"' % approved["row_version"])
        check("approved revision activates", active["status"] == "ACTIVE")

    return _failed


# ─────────── pytest entry ───────────

def test_all_role_management_checks_pass() -> None:
    failed = _run_all_checks()
    assert failed == 0, f"{failed} 件角色管理 check 失敗、見上方 FAIL: 行"


# ─────────── script 兩用區 ───────────

if __name__ == "__main__":
    failed = _run_all_checks()
    print("ROLE_MANAGEMENT_RESULT=%d/%d PASS failed=%d" % (_passed, _passed + _failed, _failed))
    raise SystemExit(1 if failed else 0)
