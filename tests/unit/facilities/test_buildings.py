#!/usr/bin/env python3
"""Building CRUD application checks（pytest + script 兩用）。

T-DEBT-04（2026-11-04）：
原本頂層 `raise SystemExit` 讓 `pytest tests/unit/` 全套 INTERNALERROR。
把 script 邏輯整段 indent 進 `_run_all_checks()`，pytest 用一個 wrapper test 收它，
script 跑法保留在 `if __name__ == "__main__":` 區塊。被測邏輯一行未動。
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from modules.facilities import application, domain  # noqa: E402

SITE = "50000000-0000-0000-0000-0000000000a1"
BUILDING = "51000000-0000-0000-0000-0000000000a1"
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

    required_domain = (
        "Building", "ValidationError", "ScopeDenied", "BuildingNotFound",
        "VersionConflict", "BuildingCodeConflict", "parse_if_match",
    )
    required_app = ("list_buildings", "create_building", "update_building")
    check("domain CRUD surface", all(hasattr(domain, name) for name in required_domain))
    check("application CRUD surface", all(hasattr(application, name) for name in required_app))

    if all(hasattr(domain, name) for name in required_domain) and all(hasattr(application, name) for name in required_app):
        item = domain.Building(
            id=BUILDING, site_id=SITE, code="MAIN", name="Main Building",
            display_order=100, status="active", row_version=1,
        )
        check("Building contract includes row_version", item.to_contract() == {
            "id": BUILDING, "site_id": SITE, "code": "MAIN", "name": "Main Building",
            "display_order": 100, "status": "active", "row_version": 1,
        })

        class Repo:
            def __init__(self, allowed=True, update_outcome="updated"):
                self.allowed = allowed
                self.update_outcome = update_outcome
                self.created = None
                self.updated = None

            def site_in_scope(self, site_id):
                return self.allowed and site_id == SITE

            def list_buildings(self, site_id, status):
                return [item]

            def create_building(self, values):
                self.created = values
                return item

            def update_building(self, building_id, site_id, expected_version, changes):
                self.updated = (building_id, site_id, expected_version, changes)
                return self.update_outcome, item if self.update_outcome == "updated" else None

        for label, args in (
            ("invalid site UUID rejected", {"site_id": "bad", "status": None}),
            ("invalid status rejected", {"site_id": SITE, "status": "deleted"}),
        ):
            try:
                application.list_buildings(Repo(), **args)
                check(label, False)
            except domain.ValidationError:
                check(label, True)

        try:
            application.list_buildings(Repo(False), site_id=SITE, status=None)
            check("out-of-scope site rejected", False)
        except domain.ScopeDenied:
            check("out-of-scope site rejected", True)

        check("allowed list returns contract page", application.list_buildings(
            Repo(), site_id=SITE, status="active") == {"items": [item.to_contract()]})

        valid_create = {"site_id": SITE, "code": "B01", "name": "Building 1", "display_order": 10}
        repo = Repo()
        check("valid create returns entity", application.create_building(repo, valid_create) is item)
        check("create forwards validated fields", repo.created == valid_create)

        for label, body in (
            ("create rejects missing field", {"site_id": SITE, "code": "B01", "name": "B"}),
            ("create rejects tenant injection", dict(valid_create, tenant_id="evil")),
            ("create rejects oversized name", dict(valid_create, name="x" * 81)),
            ("create rejects bool display_order", dict(valid_create, display_order=True)),
        ):
            try:
                application.create_building(Repo(), body)
                check(label, False)
            except domain.ValidationError:
                check(label, True)

        check("If-Match quoted version accepted", domain.parse_if_match('"7"') == 7)
        try:
            domain.parse_if_match("7")
            check("unquoted If-Match rejected", False)
        except domain.VersionConflict:
            check("unquoted If-Match rejected", True)
        try:
            domain.parse_if_match(None)
            check("missing If-Match rejected", False)
        except domain.VersionConflict:
            check("missing If-Match rejected", True)

        repo = Repo()
        updated = application.update_building(repo, BUILDING, SITE, '"1"', {"status": "inactive"})
        check("disable uses normal update", updated is item and repo.updated == (
            BUILDING, SITE, 1, {"status": "inactive"}))

        for outcome, expected in (("not_found", domain.BuildingNotFound),
                                  ("version_conflict", domain.VersionConflict)):
            try:
                application.update_building(Repo(update_outcome=outcome), BUILDING, SITE, '"1"', {"name": "N"})
                check("update maps " + outcome, False)
            except expected:
                check("update maps " + outcome, True)

        for label, body in (
            ("update rejects immutable code", {"code": "NEW"}),
            ("update rejects empty body", {}),
            ("update rejects invalid status", {"status": "deleted"}),
        ):
            try:
                application.update_building(Repo(), BUILDING, SITE, '"1"', body)
                check(label, False)
            except domain.ValidationError:
                check(label, True)

    return _failed


# ─────────── pytest entry ───────────

def test_all_building_checks_pass() -> None:
    failed = _run_all_checks()
    assert failed == 0, f"{failed} 件 Building CRUD check 失敗、見上方 FAIL: 行"


# ─────────── script 兩用區 ───────────

if __name__ == "__main__":
    failed = _run_all_checks()
    print("RESULT: %d passed, %d failed" % (_passed, _failed))
    raise SystemExit(1 if failed else 0)
