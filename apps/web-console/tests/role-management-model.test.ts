import test from "node:test";
import assert from "node:assert/strict";
import {
  buildDraftRequest,
  canActivate,
  groupCapabilities,
  summarizeImpact,
  validateDraft,
} from "../src/role-management/model.ts";

const template = {
  code: "site_manager",
  version: 1,
  name: "場域管理員",
  plain_description: "管理被授權站點內的人員、資產與設備。",
  capabilities: ["assets.asset.manage", "assets.asset.read", "facilities.building.read"],
  limitations: ["只限指定站點", "不得跨租戶"],
};

test("能力依模組分組並轉成白話", () => {
  const groups = groupCapabilities(template.capabilities);
  assert.deepEqual(groups.map((group) => group.label), ["資產", "場域"]);
  assert.equal(groups[0].items[0].label, "管理資產");
});

test("建立草稿時去重排序且不夾帶前端 tenant 以外欄位", () => {
  const request = buildDraftRequest(template, {
    tenantId: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
    roleCode: "north_site_manager",
    reason: "建立北區現場管理職責",
    scopeType: "site",
    siteId: "50000000-0000-0000-0000-0000000000a1",
    capabilities: ["assets.asset.read", "assets.asset.read", "assets.asset.manage"],
  });
  assert.deepEqual(request.capabilities, ["assets.asset.manage", "assets.asset.read"]);
  assert.deepEqual(request.scope, { type: "site", id: "50000000-0000-0000-0000-0000000000a1" });
  assert.equal(request.template_code, "site_manager");
});

test("不完整資料給管理員可修正的白話錯誤", () => {
  const errors = validateDraft({
    tenantId: "bad",
    roleCode: "A",
    reason: "太短",
    scopeType: "site",
    siteId: "",
    capabilities: [],
  });
  assert.deepEqual(Object.keys(errors).sort(), ["reason", "roleCode", "siteId", "tenantId"]);
});

test("升權必須第二人核准，衝突則不可往下", () => {
  assert.deepEqual(summarizeImpact({
    added_capabilities: ["assets.asset.manage"], removed_capabilities: [],
    affected_users: 3, conflicts: [],
  }), { tone: "warning", title: "需要第二人核准", detail: "新增 1 項能力，可能影響 3 人。" });
  assert.equal(summarizeImpact({
    added_capabilities: [], removed_capabilities: [], affected_users: 0,
    conflicts: ["TENANT_ADMIN_REQUIRES_TENANT_SCOPE"],
  }).tone, "danger");
});

test("只有完成預覽或核准的版本可啟用", () => {
  assert.equal(canActivate("DRAFT"), false);
  assert.equal(canActivate("PENDING_APPROVAL"), false);
  assert.equal(canActivate("IMPACT_PREVIEW"), true);
  assert.equal(canActivate("APPROVED"), true);
});
