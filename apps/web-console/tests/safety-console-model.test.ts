import test from "node:test";
import assert from "node:assert/strict";
import {
  buildSafetyQuery,
  collectZones,
  eventTypeLabel,
  floorZoneText,
  normalizeSafetyEvent,
  normalizeSafetyEventDetail,
  normalizeSafetyEventList,
  normalizeSafetyTransitions,
  safetyMeaning,
  severityLabel,
  statusLabel,
  subjectText,
  transitionActionLabel,
} from "../src/safety/model.ts";

const validEvent = {
  id: "10000000-0000-0000-0000-000000000001",
  event_type: "fall_suspected",
  trigger_source: "auto_rule",
  severity: "high",
  status: "open",
  engineering_score: 83.5,
  first_detected_at: "2026-10-26T08:00:00Z",
  server_received_at: "2026-10-26T08:00:03Z",
  acknowledged_at: null,
  aggregate_version: 1,
};

test("合法安全事件會正規化，疑似跌倒不會被說成醫療診斷", () => {
  const event = normalizeSafetyEvent(validEvent);
  assert.equal(event.event_type, "fall_suspected");
  assert.equal(eventTypeLabel(event.event_type), "疑似跌倒");
  assert.equal(safetyMeaning(event), "系統偵測到可能跌倒，需要真人查看；這不是醫療診斷。");
  assert.equal(severityLabel(event.severity), "高");
  assert.equal(statusLabel(event.status), "尚未接案");
});

test("未知列舉、殘缺 UUID、錯誤版本與不可信時間都會拒絕", () => {
  for (const bad of [
    { ...validEvent, event_type: "medical_diagnosis" },
    { ...validEvent, id: "not-a-uuid" },
    { ...validEvent, aggregate_version: 0 },
    { ...validEvent, server_received_at: "昨天" },
  ]) assert.throws(() => normalizeSafetyEvent(bad), /SAFETY_EVENT_CONTRACT_INVALID/);
});

test("列表與詳情契約會拒絕錯誤外形，不會默默當成空資料", () => {
  const list = normalizeSafetyEventList({ items: [validEvent], next_cursor: "next-1" });
  assert.equal(list.items.length, 1);
  assert.equal(list.next_cursor, "next-1");
  assert.throws(() => normalizeSafetyEventList({ items: "none" }), /SAFETY_LIST_CONTRACT_INVALID/);

  const detail = normalizeSafetyEventDetail({ ...validEvent, evidence_summary: { simulated: false }, transitions: [] });
  assert.deepEqual(detail.evidence_summary, { simulated: false });
  assert.throws(() => normalizeSafetyEventDetail({ ...validEvent, evidence_summary: [], transitions: [] }), /SAFETY_DETAIL_CONTRACT_INVALID/);
});

test("allow：事件帶對象欄會原樣曝露；缺漏欄位誠實回 null", () => {
  const withRefs = normalizeSafetyEvent({
    ...validEvent,
    subject_ref: "asset-0001",
    external_ref: "EXT-ABC-9",
    floor_id: "F3",
    zone_id: "Z-NW",
  });
  assert.equal(withRefs.subject_ref, "asset-0001");
  assert.equal(withRefs.external_ref, "EXT-ABC-9");
  assert.equal(withRefs.floor_id, "F3");
  assert.equal(withRefs.zone_id, "Z-NW");
  assert.equal(subjectText(withRefs), "asset-0001");
  assert.equal(floorZoneText(withRefs), "樓層 F3・區域 Z-NW");

  const bare = normalizeSafetyEvent(validEvent);
  assert.equal(bare.subject_ref, null);
  assert.equal(bare.zone_id, null);
  assert.equal(subjectText(bare), "未綁定對象");
  assert.equal(floorZoneText(bare), "未指定樓層／區域");
});

test("deny：對象欄型別錯或超長一律拒絕，不把壞資料當正常事件", () => {
  for (const bad of [
    { ...validEvent, subject_ref: 123 },
    { ...validEvent, external_ref: "" },
    { ...validEvent, floor_id: "x".repeat(129) },
    { ...validEvent, zone_id: {} },
  ]) assert.throws(() => normalizeSafetyEvent(bad), /SAFETY_EVENT_CONTRACT_INVALID/);
});

test("allow＋deny：transitions 時間軸會正規化合法轉移、拒絕壞外形", () => {
  const rows = normalizeSafetyTransitions([
    { from_status: null, to_status: "acknowledged", action_code: "acknowledge", actor_type: "human", actor_id: "u1", reason_code: null, note: null, occurred_at: "2026-10-26T08:01:00Z", classification: null, aggregate_version: 2 },
    { from_status: "acknowledged", to_status: "in_progress", action_code: "start_response", actor_type: "human", actor_id: "u1", reason_code: "dispatch", note: "派員前往", occurred_at: "2026-10-26T08:05:00Z", classification: null, aggregate_version: 3 },
  ]);
  assert.equal(rows.length, 2);
  assert.equal(rows[0].from_status, null);
  assert.equal(rows[0].to_status, "acknowledged");
  assert.equal(rows[1].note, "派員前往");
  assert.equal(transitionActionLabel("acknowledge"), "真人確認收到");
  assert.equal(transitionActionLabel("mystery_code"), "mystery_code");
  assert.equal(transitionActionLabel(null), "狀態更新");

  for (const bad of [
    [{ to_status: "teleported", occurred_at: "2026-10-26T08:01:00Z", aggregate_version: 2 }],
    [{ to_status: "acknowledged", occurred_at: "昨天", aggregate_version: 2 }],
    [{ to_status: "acknowledged", occurred_at: "2026-10-26T08:01:00Z", aggregate_version: 0 }],
  ]) assert.throws(() => normalizeSafetyTransitions(bad as Record<string, unknown>[]), /SAFETY_TRANSITION_CONTRACT_INVALID/);
});

test("區域清單去重排序並忽略未提供的事件", () => {
  const zones = collectZones([
    { zone_id: "Z-B" }, { zone_id: "Z-A" }, { zone_id: null }, { zone_id: "Z-B" },
  ]);
  assert.deepEqual(zones, ["Z-A", "Z-B"]);
});

test("查詢只帶有值的安全篩選並正確編碼游標", () => {
  assert.equal(buildSafetyQuery({
    siteId: "30000000-0000-0000-0000-000000000003",
    eventType: "sos",
    status: "open",
    cursor: "time|id + next",
  }), "?site_id=30000000-0000-0000-0000-000000000003&event_type=sos&status=open&cursor=time%7Cid+%2B+next");
  assert.equal(buildSafetyQuery({ siteId: "", eventType: "", status: "", cursor: null }), "");
});
