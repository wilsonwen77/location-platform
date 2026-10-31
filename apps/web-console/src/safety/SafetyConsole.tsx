import { useEffect, useMemo, useState, type FormEvent } from "react";
import { SafetyApi, SafetyApiProblem } from "./api";
import {
  eventTypeLabel, safetyEventTypes, safetyMeaning, safetyStatuses,
  severityLabel, statusLabel, type SafetyEvent, type SafetyEventDetail,
} from "./model";

type Props = { token: string; siteIds: string[] };

function displayTime(value: string): string {
  return new Intl.DateTimeFormat("zh-TW", { dateStyle: "short", timeStyle: "medium" }).format(new Date(value));
}

function explainError(error: unknown): string {
  if (error instanceof SafetyApiProblem) {
    const trace = error.traceId ? `（追蹤碼 ${error.traceId}）` : "";
    if (error.status === 401) return `登入已失效，請重新取得短效 Token。${trace}`;
    if (error.status === 403) return `你沒有查看這個站點安全事件的權限。${trace}`;
    if (error.status === 404) return `事件不存在，或已被權限範圍隱藏。${trace}`;
    if (error.status === 503) return `安全事件服務尚未連好資料庫，請通知系統管理員。${trace}`;
    return `${error.code}：${error.message}${trace}`;
  }
  return error instanceof Error ? error.message : "讀取安全事件時發生未預期錯誤。";
}

export function SafetyConsole({ token, siteIds }: Props) {
  const api = useMemo(() => new SafetyApi(token), [token]);
  const [events, setEvents] = useState<SafetyEvent[]>([]);
  const [selected, setSelected] = useState<SafetyEventDetail | null>(null);
  const [siteId, setSiteId] = useState("");
  const [eventType, setEventType] = useState("");
  const [status, setStatus] = useState("");
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [live, setLive] = useState(true);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);

  async function loadEvents(reset: boolean, cursor: string | null = null) {
    setBusy(true); setMessage(null);
    try {
      const result = await api.listEvents({ siteId, eventType, status, cursor });
      setEvents((current) => reset ? result.items : [...current, ...result.items]);
      setNextCursor(result.next_cursor);
      setLastUpdated(new Date());
      if (reset) setSelected(null);
    } catch (error) {
      setMessage(explainError(error));
      if (reset) { setEvents([]); setSelected(null); setNextCursor(null); }
    } finally { setBusy(false); }
  }

  useEffect(() => { void loadEvents(true); }, [api]);

  // 即時更新（WebSocket 未上線前以 10 秒輪詢備援，規格 05 W02）：
  // 靜默刷新第一頁、保留目前選取與篩選，不閃爍 busy、失敗不洗掉畫面。
  useEffect(() => {
    if (!live) return;
    let alive = true;
    const tick = async () => {
      try {
        const result = await api.listEvents({ siteId, eventType, status, cursor: null });
        if (!alive) return;
        setEvents(result.items);
        setNextCursor(result.next_cursor);
        setLastUpdated(new Date());
      } catch { /* 靜默，保留現有畫面 */ }
    };
    const t = setInterval(() => { void tick(); }, 10_000);
    return () => { alive = false; clearInterval(t); };
  }, [live, api, siteId, eventType, status]);

  async function openEvent(event: SafetyEvent) {
    setBusy(true); setMessage(null);
    try { setSelected(await api.getEvent(event.id)); }
    catch (error) { setMessage(explainError(error)); }
    finally { setBusy(false); }
  }

  function applyFilters(event: FormEvent) {
    event.preventDefault();
    void loadEvents(true);
  }

  return <section className="safety-console" aria-labelledby="safety-title">
    <header className="safety-hero">
      <div><p>Safety Watch</p><h2 id="safety-title">安全事件監看</h2></div>
      <div className="safety-live">
        <button className={`safety-live-toggle ${live ? "on" : ""}`} onClick={() => setLive((v) => !v)} aria-pressed={live}>
          <span className="safety-live-dot" />{live ? "即時更新中（每 10 秒）" : "即時更新已暫停"}
        </button>
        <small>{lastUpdated ? `最後更新 ${displayTime(lastUpdated.toISOString())}` : "尚未更新"}</small>
      </div>
      <div className="safety-boundary"><strong>目前是唯讀監看</strong><span>伺服器收到事件，不代表真人已確認或已出勤。</span></div>
    </header>

    <form className="safety-filters" onSubmit={applyFilters}>
      <label>站點<select value={siteId} onChange={(event) => setSiteId(event.target.value)}><option value="">全部授權站點</option>{siteIds.map((id) => <option key={id} value={id}>{id}</option>)}</select></label>
      <label>事件類型<select value={eventType} onChange={(event) => setEventType(event.target.value)}><option value="">全部類型</option>{safetyEventTypes.map((type) => <option key={type} value={type}>{eventTypeLabel(type)}</option>)}</select></label>
      <label>處理狀態<select value={status} onChange={(event) => setStatus(event.target.value)}><option value="">全部狀態</option>{safetyStatuses.map((item) => <option key={item} value={item}>{statusLabel(item)}</option>)}</select></label>
      <button className="button primary" disabled={busy}>套用篩選</button>
    </form>

    {message && <div className="status-message danger" role="alert">{message}</div>}
    <div className="safety-grid">
      <div className="safety-list" aria-busy={busy}>
        <div className="section-heading"><span>事件清單</span><strong>{busy ? "讀取中" : `${events.length} 筆`}</strong></div>
        {!busy && events.length === 0 ? <div className="empty-state large"><b>目前沒有事件</b><span>你可以換站點或狀態再查一次。</span></div> : events.map((item) =>
          <button key={item.id} className={`safety-card severity-${item.severity} ${selected?.id === item.id ? "selected" : ""}`} onClick={() => void openEvent(item)}>
            <span className="safety-card-top"><b>{eventTypeLabel(item.event_type)}</b><em>{severityLabel(item.severity)}</em></span>
            <span className="safety-status">{statusLabel(item.status)}</span>
            <small>{displayTime(item.server_received_at)}</small>
            <small className="event-id">{item.id}</small>
          </button>)}
        {nextCursor && <button className="button secondary full" onClick={() => void loadEvents(false, nextCursor)} disabled={busy}>載入下一頁</button>}
      </div>

      <aside className="safety-detail" aria-label="安全事件詳情">
        <div className="section-heading"><span>事件詳情</span><strong>{selected ? `v${selected.aggregate_version}` : "—"}</strong></div>
        {!selected ? <div className="empty-state large"><b>請選一筆事件</b><span>這裡會顯示系統看到的證據與正確解讀方式。</span></div> : <>
          <div className={`safety-detail-title severity-${selected.severity}`}><span>{severityLabel(selected.severity)}</span><h3>{eventTypeLabel(selected.event_type)}</h3><p>{safetyMeaning(selected)}</p></div>
          <dl className="safety-facts">
            <dt>目前狀態</dt><dd>{statusLabel(selected.status)}</dd>
            <dt>第一次偵測</dt><dd>{displayTime(selected.first_detected_at)}</dd>
            <dt>伺服器收到</dt><dd>{displayTime(selected.server_received_at)}</dd>
            <dt>真人確認時間</dt><dd>{selected.acknowledged_at ? displayTime(selected.acknowledged_at) : "尚未有真人確認紀錄"}</dd>
            <dt>工程排序分數</dt><dd>{selected.engineering_score ?? "未提供"}（不是機率）</dd>
          </dl>
          <details><summary>查看技術證據</summary><pre>{JSON.stringify(selected.evidence_summary, null, 2)}</pre></details>
          <div className="safety-next"><strong>下一階段才會加入</strong><p>真人接案、開始處理、確認真偽與結案；後端端點尚未施工，所以這裡不放假的操作按鈕。</p></div>
        </>}
      </aside>
    </div>
  </section>;
}
