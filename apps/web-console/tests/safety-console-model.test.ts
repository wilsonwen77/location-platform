import test from "node:test";
import assert from "node:assert/strict";
import {
  buildSafetyQuery,
  eventTypeLabel,
  normalizeSafetyEvent,
  normalizeSafetyEventDetail,
  normalizeSafetyEventList,
  safetyMeaning,
  severityLabel,
  statusLabel,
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

test("查詢只帶有值的安全篩選並正確編碼游標", () => {
  assert.equal(buildSafetyQuery({
    siteId: "30000000-0000-0000-0000-000000000003",
    eventType: "sos",
    status: "open",
    cursor: "time|id + next",
  }), "?site_id=30000000-0000-0000-0000-000000000003&event_type=sos&status=open&cursor=time%7Cid+%2B+next");
  assert.equal(buildSafetyQuery({ siteId: "", eventType: "", status: "", cursor: null }), "");
});
