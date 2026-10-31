import { useEffect, useMemo, useState, type FormEvent } from "react";
import { SafetyApi, SafetyApiProblem } from "./api";
import {
  collectZones, eventTypeLabel, floorZoneText, normalizeSafetyTransitions,
  safetyEventTypes, safetyMeaning, safetySeverities, safetyStatuses, severityLabel,
  statusLabel, subjectText, transitionActionLabel,
  type SafetyEvent, type SafetyEventDetail, type SafetySeverity, type SafetyTransition,
} from "./model";

type Props = { token: string; siteIds: string[] };

function displayTime(value: string): string {
  return new Intl.DateTimeFormat("zh-TW", { dateStyle: "short", timeStyle: "medium" }).format(new Date(value));
}

// fail-closed 白話錯誤：已知狀態碼給可行動說明，未知一律顯示原碼＋追蹤碼，不假裝成功。
function explainError(error: unknown): string {
  if (error instanceof SafetyApiProblem) {
    const trace = error.traceId ? `（追蹤碼 ${error.traceId}）` : "";
    if (error.status === 401) return `登入已失效，請重新取得短效 Token。${trace}`;
    if (error.status === 403) return `你沒有查看這個站點安全事件的權限。${trace}`;
    if (error.status === 404) return `事件不存在，或已被權限範圍隱藏。${trace}`;
    if (error.status === 503) return `安全事件服務尚未連好資料庫，請通知系統管理員。${trace}`;
    return `${error.code}：${error.message}${trace}`;
  }
  if (error instanceof Error && /CONTRACT_INVALID/.test(error.message))
    return "安全事件服務回傳了無法辨識的資料格式，已停止顯示以免誤判；請通知系統管理員。";
  return error instanceof Error ? error.message : "讀取安全事件時發生未預期錯誤。";
}

export function SafetyWorkspace({ token, siteIds }: Props) {
  const api = useMemo(() => new SafetyApi(token), [token]);
  const [events, setEvents] = useState<SafetyEvent[]>([]);
  const [selected, setSelected] = useState<SafetyEventDetail | null>(null);
  const [transitions, setTransitions] = useState<SafetyTransition[]>([]);
  // 伺服器端篩選（契約支援）：站點／類型／狀態。
  const [siteId, setSiteId] = useState("");
  const [eventType, setEventType] = useState("");
  const [status, setStatus] = useState("");
  // 前端檢視篩選（伺服器清單端點未提供這兩個參數）：嚴重度／區域。
  const [severity, setSeverity] = useState<"" | SafetySeverity>("");
  const [zone, setZone] = useState("");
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
      if (reset) { setSelected(null); setTransitions([]); }
    } catch (error) {
      setMessage(explainError(error));
      if (reset) { setEvents([]); setSelected(null); setTransitions([]); setNextCursor(null); }
    } finally { setBusy(false); }
  }

  useEffect(() => { void loadEvents(true); }, [api]);

  // 即時更新：沿用既有 Safety 監看台的 10 秒輪詢備援（規格 05 W02）。
  // 靜默刷新第一頁、保留選取與篩選，不閃爍 busy，失敗不洗掉畫面。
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
    const timer = setInterval(() => { void tick(); }, 10_000);
    return () => { alive = false; clearInterval(timer); };
  }, [live, api, siteId, eventType, status]);

  async function openEvent(event: SafetyEvent) {
    setBusy(true); setMessage(null);
    try {
      const detail = await api.getEvent(event.id);
      setSelected(detail);
      setTransitions(normalizeSafetyTransitions(detail.transitions));
    } catch (error) {
      setMessage(explainError(error));
      setSelected(null); setTransitions([]);
    } finally { setBusy(false); }
  }

  function applyFilters(event: FormEvent) {
    event.preventDefault();
    void loadEvents(true);
  }

  const zones = useMemo(() => collectZones(events), [events]);
  // 前端檢視篩選疊加在已載入事件上；伺服器端已套用站點／類型／狀態。
  const visible = useMemo(
    () => events.filter((item) =>
      (!severity || item.severity === severity) && (!zone || item.zone_id === zone)),
    [events, severity, zone],
  );
  const refined = severity !== "" || zone !== "";

  return <section className="safety-ws" aria-labelledby="safety-ws-title">
    <header className="safety-ws-hero">
      <div className="safety-ws-headline">
        <p>Safety Operations</p>
        <h2 id="safety-ws-title">安全事件工作區</h2>
      </div>
      <div className="safety-ws-live">
        <button type="button" className={`safety-live-toggle ${live ? "on" : ""}`} onClick={() => setLive((value) => !value)} aria-pressed={live}>
          <span className="safety-live-dot" />{live ? "即時更新中（每 10 秒）" : "即時更新已暫停"}
        </button>
        <small>{lastUpdated ? `最後更新 ${displayTime(lastUpdated.toISOString())}` : "尚未更新"}</small>
      </div>
      <div className="safety-ws-boundary">
        <strong>唯讀監看</strong>
        <span>「伺服器已收到」不等於「真人已確認」；疑似類事件為系統提示，非醫療診斷或現場最終判斷。</span>
      </div>
    </header>

    <form className="safety-ws-filters" onSubmit={applyFilters}>
      <div className="safety-ws-filtergroup" aria-label="伺服器端篩選">
        <span className="safety-ws-filtertag">後端查詢</span>
        <label>站點<select value={siteId} onChange={(event) => setSiteId(event.target.value)}><option value="">全部授權站點</option>{siteIds.map((id) => <option key={id} value={id}>{id}</option>)}</select></label>
        <label>事件類型<select value={eventType} onChange={(event) => setEventType(event.target.value)}><option value="">全部類型</option>{safetyEventTypes.map((type) => <option key={type} value={type}>{eventTypeLabel(type)}</option>)}</select></label>
        <label>處理狀態<select value={status} onChange={(event) => setStatus(event.target.value)}><option value="">全部狀態</option>{safetyStatuses.map((item) => <option key={item} value={item}>{statusLabel(item)}</option>)}</select></label>
        <button className="button primary" disabled={busy}>套用查詢</button>
      </div>
      <div className="safety-ws-filtergroup" aria-label="本頁檢視篩選">
        <span className="safety-ws-filtertag muted">本頁檢視</span>
        <label>嚴重度<select value={severity} onChange={(event) => setSeverity(event.target.value as "" | SafetySeverity)}><option value="">全部嚴重度</option>{safetySeverities.map((item) => <option key={item} value={item}>{severityLabel(item)}</option>)}</select></label>
        <label>區域<select value={zone} onChange={(event) => setZone(event.target.value)} disabled={zones.length === 0}><option value="">{zones.length === 0 ? "本頁無區域資料" : "全部區域"}</option>{zones.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
      </div>
    </form>

    {message && <div className="status-message danger" role="alert">{message}</div>}

    <div className="safety-ws-grid">
      <div className="safety-ws-list" aria-busy={busy}>
        <div className="section-heading">
          <span>事件清單</span>
          <strong>{busy ? "讀取中" : refined ? `顯示 ${visible.length} / 已載入 ${events.length}` : `${events.length} 筆`}</strong>
        </div>
        <div className="safety-ws-colhead" role="row">
          <span>類型／嚴重度</span><span>對象</span><span>樓層／區域</span><span>時間／狀態</span>
        </div>
        {!busy && visible.length === 0
          ? <div className="empty-state large"><b>目前沒有符合的事件</b><span>{events.length === 0 ? "你可以換站點、類型或狀態再查一次。" : "本頁沒有符合嚴重度／區域的事件，可放寬檢視篩選。"}</span></div>
          : visible.map((item) =>
            <button key={item.id} type="button" className={`safety-ws-row severity-${item.severity} ${selected?.id === item.id ? "selected" : ""}`} onClick={() => void openEvent(item)}>
              <span className="safety-ws-cell type">
                <b>{eventTypeLabel(item.event_type)}</b>
                <em className={`sev-${item.severity}`}>{severityLabel(item.severity)}</em>
              </span>
              <span className="safety-ws-cell subject">
                <b>{subjectText(item)}</b>
                {item.external_ref && <small>外部 {item.external_ref}</small>}
              </span>
              <span className="safety-ws-cell zone">{floorZoneText(item)}</span>
              <span className="safety-ws-cell when">
                <b>{statusLabel(item.status)}</b>
                <small>{displayTime(item.server_received_at)}</small>
              </span>
            </button>)}
        {nextCursor && <button type="button" className="button secondary full" onClick={() => void loadEvents(false, nextCursor)} disabled={busy}>載入下一頁</button>}
      </div>

      <aside className="safety-ws-detail" aria-label="安全事件詳情">
        <div className="section-heading"><span>事件詳情</span><strong>{selected ? `v${selected.aggregate_version}` : "—"}</strong></div>
        {!selected
          ? <div className="empty-state large"><b>請選一筆事件</b><span>這裡會顯示對象、位置、系統證據與正確解讀，以及人工處理時間軸。</span></div>
          : <>
            <div className={`safety-detail-title severity-${selected.severity}`}>
              <span>{severityLabel(selected.severity)}</span>
              <h3>{eventTypeLabel(selected.event_type)}</h3>
              <p>{safetyMeaning(selected)}</p>
            </div>
            <dl className="safety-facts">
              <dt>對象（平台代號）</dt><dd>{subjectText(selected)}</dd>
              <dt>外部代號</dt><dd>{selected.external_ref ?? "未提供"}</dd>
              <dt>樓層／區域</dt><dd>{floorZoneText(selected)}</dd>
              <dt>目前狀態</dt><dd>{statusLabel(selected.status)}</dd>
              <dt>第一次偵測</dt><dd>{displayTime(selected.first_detected_at)}</dd>
              <dt>伺服器收到</dt><dd>{displayTime(selected.server_received_at)}</dd>
              <dt>真人確認時間</dt><dd>{selected.acknowledged_at ? displayTime(selected.acknowledged_at) : "尚未有真人確認紀錄"}</dd>
              <dt>工程排序分數</dt><dd>{selected.engineering_score ?? "未提供"}（不是機率）</dd>
            </dl>

            <div className="safety-ws-timeline">
              <div className="section-heading"><span>人工處理時間軸</span><strong>{transitions.length ? `${transitions.length} 筆` : "尚無"}</strong></div>
              {transitions.length === 0
                ? <p className="safety-ws-timeline-empty">目前還沒有真人處理紀錄。系統只收到事件，尚未有人接案或轉移狀態。</p>
                : <ol className="safety-ws-steps">
                  {transitions.map((step) =>
                    <li key={step.aggregate_version} className="safety-ws-step">
                      <span className="safety-ws-step-dot" aria-hidden="true" />
                      <div className="safety-ws-step-body">
                        <div className="safety-ws-step-head">
                          <b>{transitionActionLabel(step.action_code)}</b>
                          <small>{displayTime(step.occurred_at)}</small>
                        </div>
                        <span className="safety-ws-step-flow">{step.from_status ? statusLabel(step.from_status) : "新事件"} → {statusLabel(step.to_status)}</span>
                        <small className="safety-ws-step-meta">
                          {step.actor_type ? `處理者：${step.actor_type}` : "處理者未提供"}
                          {step.reason_code ? `・原因 ${step.reason_code}` : ""}
                        </small>
                        {step.note && <p className="safety-ws-step-note">{step.note}</p>}
                      </div>
                    </li>)}
                </ol>}
            </div>

            <details><summary>查看技術證據</summary><pre>{JSON.stringify(selected.evidence_summary, null, 2)}</pre></details>
            <div className="safety-next">
              <strong>下一階段才會加入</strong>
              <p>真人接案、開始處理、確認真偽與結案等操作，後端端點尚未全部施工，所以這裡不放假的操作按鈕。</p>
            </div>
          </>}
      </aside>
    </div>
  </section>;
}
