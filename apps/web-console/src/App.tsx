import { useMemo, useState, lazy, Suspense, type FormEvent } from "react";
import { ApiProblem, RoleApi, type RoleAssignment } from "./role-management/api";
import { SessionApi } from "./shell/api";
import { SessionPanel } from "./shell/SessionPanel";
import { DevLoginPanel } from "./shell/DevLoginPanel";
import type { CurrentUser } from "./shell/model";
import { SafetyConsole } from "./safety/SafetyConsole";
import { SafetyWorkspace } from "./safety/SafetyWorkspace";
import { CopConsole } from "./cop/CopConsole";
import { CivilDefDemo } from "./civildef/CivilDefDemo";
import { SceneSwitcher } from "./scenes/SceneSwitcher";
import type { SceneCode } from "./scenes/model";
import { getSceneConfig } from "./scenes/model";
import { Scene3DPreview } from "./scene3d/Scene3DPreview";
import { resolveScene3D } from "./scene3d/model";
import { Scene3DStatus } from "./scene3d/Scene3DStatus.tsx";
import { ScenePanelsSummary } from "./scenes/ScenePanelsSummary.tsx";
import { OperationsWorkspace } from "./operations/OperationsWorkspace.tsx";
import { LocaleSwitcher } from "./i18n/LocaleSwitcher.tsx";
import { localeText, normalizeLocale, type Locale } from "./i18n/catalog.ts";
import { CareOverviewPreview } from "./previews/CareOverviewPreview.tsx";
import { UIShowcaseBoard } from "./previews/UIShowcaseBoard.tsx";
// 2026-12-17 Wilson: maplibre lazy-load、首頁不載入 ~800KB 地圖程式庫、點 Emergency Map 按鈕才動態 import
const EmergencyMapShell = lazy(() => import("./showcase/EmergencyMapShell"));
const EnterpriseLanding = lazy(() => import("./showcase/EnterpriseLanding").then((m) => ({ default: m.EnterpriseLanding })));
const CommunityPage = lazy(() => import("./community/CommunityPage").then((m) => ({ default: m.CommunityPage })));
import {
  buildDraftRequest, canActivate, capabilityLabel, groupCapabilities, makeIdempotencyKey,
  summarizeImpact, validateDraft, type DraftInput, type RoleImpact, type RoleRevision,
  type RoleTemplate,
} from "./role-management/model";

const blankDraft: DraftInput = {
  tenantId: "", roleCode: "", reason: "", scopeType: "tenant", siteId: "", capabilities: [],
};
const tokenSafetyNotice = "Token 只留在這個頁面的記憶體";

// 區域防護地圖（COP）屬國防敏感模組，僅授權人員（如軍購局審查人員）可見。
// 前端為 fail-closed 存取閘；後端仍是最終權限判斷（見頂部安全提醒）。
// 註：目前後端 /v1/me 的 roles 尚為殘留空陣列（RBAC 屬後續後端任務），
// 故正式建置預設對所有人關閉；開發建置解鎖以利測試。
const COP_AUTHORIZED_ROLES = ["cop_viewer", "defense_ops", "platform_admin"];
const COP_DEV_UNLOCK = (import.meta as unknown as { env?: { DEV?: boolean } }).env?.DEV === true;
function canViewCop(user: CurrentUser | null): boolean {
  if (!user) return false;
  if (user.roles.some((role) => COP_AUTHORIZED_ROLES.includes(role))) return true;
  return COP_DEV_UNLOCK;
}

function StatusMessage({ message }: { message: { tone: string; text: string } | null }) {
  if (!message) return null;
  return <div className={`status-message ${message.tone}`} role="status">{message.text}</div>;
}

export default function App() {
  if (typeof window !== "undefined" && new URLSearchParams(window.location.search).get("preview") === "showcase") {
    return <UIShowcaseBoard />;
  }
  if (typeof window !== "undefined" && new URLSearchParams(window.location.search).get("preview") === "care") {
    return <CareOverviewPreview />;
  }
  const [token, setToken] = useState("");
  const [currentUser, setCurrentUser] = useState<CurrentUser | null>(null);
  const [workspaceTenantId, setWorkspaceTenantId] = useState<string | null>(null);
  const [templates, setTemplates] = useState<RoleTemplate[]>([]);
  const [selected, setSelected] = useState<RoleTemplate | null>(null);
  const [draft, setDraft] = useState<DraftInput>(blankDraft);
  const [revision, setRevision] = useState<RoleRevision | null>(null);
  const [impact, setImpact] = useState<RoleImpact | null>(null);
  const [approvalReason, setApprovalReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: string; text: string } | null>(null);
  const [workspaceModule, setWorkspaceModule] = useState<"roles" | "safety" | "safety-ops" | "cop" | "civildef" | "scenes" | "operations">("roles");
  const [sceneCode, setSceneCode] = useState<SceneCode>("hospital");
  const [locale, setLocale] = useState<Locale>(() => normalizeLocale(typeof navigator === "undefined" ? "zh-TW" : navigator.language === "zh-TW" ? "zh-TW" : "en"));
  const [mode, setMode] = useState<"design" | "assign">("design");
  const [assignment, setAssignment] = useState({ tenantId: "", principalId: "", roleCode: "", siteId: "", validUntil: "", reason: "" });
  const [assignmentResult, setAssignmentResult] = useState<RoleAssignment | null>(null);
  const [revokeReason, setRevokeReason] = useState("");
  const [showEmergencyMap, setShowEmergencyMap] = useState(false);
  // Enterprise 英文展示 landing：預設若 URL 有 ?enterprise=1 或根路徑 ?view=landing 時顯示；
  // 展示用途、不影響既有 console 流程；topbar 加一個 Enterprise 按鈕也能開。
  const [showEnterprise, setShowEnterprise] = useState(() => {
    if (typeof window === "undefined") return false;
    const p = new URLSearchParams(window.location.search);
    return p.get("enterprise") === "1" || p.get("view") === "landing";
  });
  const [showCommunity, setShowCommunity] = useState(() => {
    if (typeof window === "undefined") return false;
    return new URLSearchParams(window.location.search).get("view") === "community";
  });

  // API 固定走目前網站的同源路徑，避免管理員 Token 被送到任意網址。
  const api = useMemo(() => new RoleApi("", token), [token]);
  const sessionApi = useMemo(() => new SessionApi(token), [token]);
  const errors = validateDraft(draft);
  const availableCapabilities = useMemo(
    () => [...new Set(templates.flatMap((template) => template.capabilities))],
    [templates],
  );

  function explainError(error: unknown) {
    if (error instanceof ApiProblem) {
      const suffix = error.traceId ? `（追蹤碼 ${error.traceId}）` : "";
      return `${error.code}：${error.message}${suffix}`;
    }
    return error instanceof Error ? error.message : "發生未預期的錯誤。";
  }

  async function run(action: () => Promise<void>) {
    setBusy(true); setMessage(null);
    try { await action(); } catch (error) { setMessage({ tone: "danger", text: explainError(error) }); }
    finally { setBusy(false); }
  }

  async function connectSession() {
    setCurrentUser(null);
    await run(async () => {
      if (!token.trim()) throw new Error("請先貼上目前工作階段的登入 Token。Token 不會存進瀏覽器。");
      const user = await sessionApi.getCurrentUser();
      const tenantChanged = workspaceTenantId !== null && workspaceTenantId !== user.tenant_id;
      if (tenantChanged) clearWorkspaceData();
      setWorkspaceTenantId(user.tenant_id);
      setCurrentUser(user);
      try {
        const items = await api.listTemplates();
        setTemplates(items);
        if ((tenantChanged || !selected) && items[0]) chooseTemplate(items[0]);
        setMessage({ tone: "safe", text: `已驗證 ${user.display_name}，並載入 ${items.length} 套角色範本。` });
      } catch (error) {
        clearWorkspaceData();
        if (error instanceof ApiProblem && error.status === 403) {
          setWorkspaceModule("safety");
          setMessage({ tone: "warning", text: `已驗證 ${user.display_name}；你沒有角色管理權限，已開啟其他可用模組。` });
          return;
        }
        setMessage({ tone: "warning", text: `已驗證 ${user.display_name}，但角色管理目前無法載入；其他模組仍可使用。${explainError(error)}` });
      }
    });
  }

  function clearWorkspaceData() {
    setTemplates([]);
    setSelected(null);
    setDraft(blankDraft);
    setRevision(null);
    setImpact(null);
    setApprovalReason("");
    setAssignment({ tenantId: "", principalId: "", roleCode: "", siteId: "", validUntil: "", reason: "" });
    setAssignmentResult(null);
    setRevokeReason("");
  }

  function handleTokenChange(nextToken: string) {
    setToken(nextToken);
    if (currentUser) {
      setCurrentUser(null);
      setMessage({ tone: "warning", text: "Token 已變更，請先重新驗證身分；同一客戶的未完成工作會暫時保留。" });
    }
  }

  function logout() {
    setToken("");
    setCurrentUser(null);
    setWorkspaceTenantId(null);
    setWorkspaceModule("roles");
    clearWorkspaceData();
    setMessage({ tone: "safe", text: "已登出；Token 與這一頁的工作資料都已清除。" });
  }

  function chooseTemplate(template: RoleTemplate) {
    setSelected(template); setRevision(null); setImpact(null);
    setDraft((current) => ({ ...current, roleCode: current.roleCode || template.code,
      capabilities: [...template.capabilities] }));
  }

  function toggleCapability(code: string) {
    setDraft((current) => ({ ...current, capabilities: current.capabilities.includes(code)
      ? current.capabilities.filter((item) => item !== code)
      : [...current.capabilities, code] }));
  }

  async function createDraft(event: FormEvent) {
    event.preventDefault();
    await run(async () => {
      if (!selected) throw new Error("請先選一套角色範本。");
      const created = await api.createRevision(buildDraftRequest(selected, draft), makeIdempotencyKey("role-draft"));
      setRevision(created); setImpact(null);
      setMessage({ tone: "safe", text: "角色草稿已建立。下一步請先預覽影響。" });
    });
  }

  async function preview() {
    if (!revision) return;
    await run(async () => {
      const next = await api.previewRevision(revision.id);
      setImpact(next); setRevision(next);
      setMessage({ tone: next.conflicts.length ? "danger" : "safe", text: "影響預覽已更新。" });
    });
  }

  async function approve() {
    if (!revision) return;
    await run(async () => {
      if (approvalReason.trim().length < 4) throw new Error("核准原因至少需要 4 個字。");
      const next = await api.approveRevision(revision.id, revision.content_hash, approvalReason);
      setRevision(next); setMessage({ tone: "safe", text: "升權已由目前核准者核准。" });
    });
  }

  async function activate() {
    if (!revision) return;
    await run(async () => {
      const next = await api.activateRevision(revision.id, revision.row_version);
      setRevision(next); setMessage({ tone: "safe", text: "角色版本已啟用。" });
    });
  }

  async function assign(event: FormEvent) {
    event.preventDefault();
    await run(async () => {
      if (assignment.reason.trim().length < 8) throw new Error("指派原因至少需要 8 個字。");
      const payload: Record<string, string> = {
        tenant_id: assignment.tenantId.trim(), principal_id: assignment.principalId.trim(),
        role_code: assignment.roleCode.trim(), reason: assignment.reason.trim(),
      };
      if (assignment.siteId.trim()) payload.site_id = assignment.siteId.trim();
      if (assignment.validUntil) payload.valid_until = new Date(assignment.validUntil).toISOString();
      const result = await api.assignRole(payload, makeIdempotencyKey("role-assignment"));
      setAssignmentResult(result); setMessage({ tone: "safe", text: "角色已指派。" });
    });
  }

  async function revoke() {
    if (!assignmentResult) return;
    await run(async () => {
      if (revokeReason.trim().length < 8) throw new Error("撤銷原因至少需要 8 個字。");
      const result = await api.revokeAssignment(assignmentResult.id, revokeReason);
      setAssignmentResult(result); setMessage({ tone: "safe", text: "角色指派已撤銷。" });
    });
  }

  const impactSummary = impact ? summarizeImpact(impact) : null;

  return <main className="app-shell">
    <header className="topbar">
      <div><p className="product-name">Location Control</p><h1>{localeText(locale, "productName")}</h1></div>
      <LocaleSwitcher value={locale} onChange={setLocale} />
      <button type="button" onClick={() => setShowEmergencyMap(true)} style={{ marginLeft: 8, padding: "6px 12px", borderRadius: 18, border: "1px solid #dadce0", background: "#fff", color: "#1a73e8", fontWeight: 500, cursor: "pointer", fontSize: 13 }} aria-label="Open Emergency Map">🚨 Emergency Map</button>
      <button type="button" onClick={() => setShowEnterprise(true)} style={{ marginLeft: 8, padding: "6px 12px", borderRadius: 18, border: "1px solid #dadce0", background: "#fff", color: "#0f172a", fontWeight: 500, cursor: "pointer", fontSize: 13 }} aria-label="Open Enterprise Landing">🏢 Enterprise</button>
      {/* 2026-12-17 Wilson: 粉絲團入口（站內公告頁）*/}
      <button type="button" onClick={() => setShowCommunity(true)} style={{ marginLeft: 8, padding: "6px 12px", borderRadius: 18, border: "1px solid #dadce0", background: "#fff", color: "#0f9d58", fontWeight: 500, cursor: "pointer", fontSize: 13 }} aria-label="Open Community">🌿 社群</button>
      <div className="context-strip" aria-label="安全提醒"><span className="pulse" />前端只提出申請，後端才是最後權限判斷；安全事件也遵守同一原則</div>
    </header>
    {showEmergencyMap && (
      <Suspense fallback={<div style={{ position: "fixed", inset: 0, display: "grid", placeItems: "center", background: "rgba(255,255,255,0.9)", fontSize: 18, color: "#1a73e8", zIndex: 9999 }}>🗺 Loading map…</div>}>
        <EmergencyMapShell defaultLocale={locale === "en" ? "en" : "zh-TW"} onClose={() => setShowEmergencyMap(false)} />
      </Suspense>
    )}
    {showEnterprise && (
      <Suspense fallback={<div style={{ position: "fixed", inset: 0, display: "grid", placeItems: "center", background: "#fff", fontSize: 18 }}>Loading…</div>}>
        <EnterpriseLanding onOpenMap={() => { setShowEnterprise(false); setShowEmergencyMap(true); }} onClose={() => setShowEnterprise(false)} />
      </Suspense>
    )}
    {showCommunity && (
      <Suspense fallback={<div style={{ position: "fixed", inset: 0, display: "grid", placeItems: "center", background: "#fff", fontSize: 18 }}>Loading…</div>}>
        <CommunityPage locale={locale === "en" ? "en" : "zh-TW"} onClose={() => setShowCommunity(false)} />
      </Suspense>
    )}

    {!currentUser && <DevLoginPanel busy={busy} locale={locale} onToken={(tok) => { handleTokenChange(tok); setTimeout(() => connectSession(), 0); }} />}
    <SessionPanel token={token} tokenNotice={tokenSafetyNotice} currentUser={currentUser} busy={busy} locale={locale} onTokenChange={handleTokenChange} onConnect={connectSession} onLogout={logout} />
    <StatusMessage message={message} />

    {currentUser ? <><nav className="module-switch" aria-label="總控台模組">
      <button aria-current={workspaceModule === "roles" ? "page" : undefined} onClick={() => setWorkspaceModule("roles")}><span>01</span>角色與權限</button>
      <button aria-current={workspaceModule === "safety" ? "page" : undefined} onClick={() => setWorkspaceModule("safety")}><span>02</span>安全事件</button>
      <button aria-current={workspaceModule === "safety-ops" ? "page" : undefined} onClick={() => setWorkspaceModule("safety-ops")}><span>03</span>安全事件工作區</button>
      {canViewCop(currentUser) && <button aria-current={workspaceModule === "cop" ? "page" : undefined} onClick={() => setWorkspaceModule("cop")}><span>04</span>區域防護地圖</button>}
      {canViewCop(currentUser) && <button aria-current={workspaceModule === "civildef" ? "page" : undefined} onClick={() => setWorkspaceModule("civildef")}><span>05</span>民防疏散演示</button>}
      <button aria-current={workspaceModule === "scenes" ? "page" : undefined} onClick={() => setWorkspaceModule("scenes")}><span>06</span>場景與樓層預覽</button>
      <button aria-current={workspaceModule === "operations" ? "page" : undefined} onClick={() => setWorkspaceModule("operations")}><span>07</span>清點與交接</button>
    </nav>

    {workspaceModule === "civildef" && canViewCop(currentUser) ? <CivilDefDemo key={`civildef:${currentUser.tenant_id}:${token}`} token={token} siteIds={currentUser.site_ids} /> : workspaceModule === "cop" && canViewCop(currentUser) ? <CopConsole key={`cop:${currentUser.tenant_id}:${token}`} token={token} siteIds={currentUser.site_ids} /> : workspaceModule === "safety-ops" ? <SafetyWorkspace key={`ops:${currentUser.tenant_id}:${token}`} token={token} siteIds={currentUser.site_ids} /> : workspaceModule === "safety" ? <SafetyConsole key={`${currentUser.tenant_id}:${token}`} token={token} siteIds={currentUser.site_ids} /> : workspaceModule === "operations" ? <OperationsWorkspace siteId={currentUser.site_ids[0] ?? ""} token={token} /> : workspaceModule === "scenes" ? <section className="workspace" aria-label="場景與樓層預覽"><div className="editor"><div className="section-heading"><span>場景選擇</span><strong>{getSceneConfig(sceneCode).label}</strong></div><SceneSwitcher active={sceneCode} onChange={setSceneCode} /><ScenePanelsSummary code={sceneCode} /></div><div><Scene3DStatus state={resolveScene3D(false, "full", false)} /><Scene3DPreview state={resolveScene3D(false, "full", false)} floor="1F" nextFloor="2F" /></div></section> : <><nav className="mode-switch" aria-label="角色管理工作">
      <button aria-current={mode === "design" ? "page" : undefined} onClick={() => setMode("design")}>設計／啟用</button>
      <button aria-current={mode === "assign" ? "page" : undefined} onClick={() => setMode("assign")}>指派／撤銷</button>
    </nav>

    {mode === "design" ? <section className="workspace">
      <aside className="template-rail" aria-label="角色範本">
        <div className="section-heading"><span>選一個起點</span><strong>{templates.length || "—"}</strong></div>
        {templates.length === 0 ? <div className="empty-state"><b>尚未載入範本</b><span>連接後會出現六套常用角色。</span></div> : templates.map((template) =>
          <button key={template.code} className={`template-choice ${selected?.code === template.code ? "selected" : ""}`} onClick={() => chooseTemplate(template)}>
            <span>{template.name}</span><small>{template.plain_description}</small>
          </button>)}
      </aside>

      <form className="editor" onSubmit={createDraft}>
        <div className="section-heading"><span>調整這個角色</span><strong>{selected ? `v${selected.version}` : "—"}</strong></div>
        {!selected ? <div className="empty-state large"><b>先選一套範本</b><span>系統會把範本複製成客戶自己的版本，不會修改中央範本。</span></div> : <>
          <div className="role-intro"><h2>{selected.name}</h2><p>{selected.plain_description}</p></div>
          <div className="field-grid">
            <label>客戶 UUID<input value={draft.tenantId} onChange={(e) => setDraft({ ...draft, tenantId: e.target.value })} aria-invalid={!!errors.tenantId} />{errors.tenantId && <small className="field-error">{errors.tenantId}</small>}</label>
            <label>角色代碼<input value={draft.roleCode} onChange={(e) => setDraft({ ...draft, roleCode: e.target.value })} aria-invalid={!!errors.roleCode} />{errors.roleCode && <small className="field-error">{errors.roleCode}</small>}</label>
            <label>適用範圍<select value={draft.scopeType} onChange={(e) => setDraft({ ...draft, scopeType: e.target.value as "tenant" | "site" })}><option value="tenant">整個客戶</option><option value="site">指定站點</option></select></label>
            {draft.scopeType === "site" && <label>站點 UUID<input value={draft.siteId} onChange={(e) => setDraft({ ...draft, siteId: e.target.value })} aria-invalid={!!errors.siteId} />{errors.siteId && <small className="field-error">{errors.siteId}</small>}</label>}
          </div>
          <fieldset className="capability-editor"><legend>這個角色可以做什麼</legend>
            {groupCapabilities(availableCapabilities).map((group) => <div className="capability-group" key={group.module}><h3>{group.label}</h3>{group.items.map((item) => <label key={item.code} className="check-row"><input type="checkbox" checked={draft.capabilities.includes(item.code)} onChange={() => toggleCapability(item.code)} /><span>{item.label}<small>{item.code}</small></span></label>)}</div>)}
          </fieldset>
          <label className="reason-field">建立原因<textarea rows={3} value={draft.reason} onChange={(e) => setDraft({ ...draft, reason: e.target.value })} placeholder="例如：北區廠務主管需要管理自己站點的資產與大樓" />{errors.reason && <small className="field-error">{errors.reason}</small>}</label>
          <div className="limitations"><strong>這套範本的限制</strong><ul>{selected.limitations.map((item) => <li key={item}>{item}</li>)}</ul></div>
          <button className="button primary full" disabled={busy || Object.keys(errors).length > 0}>建立角色草稿</button>
        </>}
      </form>

      <aside className="flight-panel" aria-label="角色版本流程">
        <div className="section-heading"><span>發布檢查</span><strong>{revision?.status ?? "尚未開始"}</strong></div>
        <ol className="flight-steps">
          <li className={revision ? "done" : "active"}><b>1</b><span>建立草稿<small>留下原因與不可變內容雜湊</small></span></li>
          <li className={impact ? "done" : revision ? "active" : ""}><b>2</b><span>預覽影響<small>看增加、移除與影響人數</small></span></li>
          <li className={revision?.status === "APPROVED" || revision?.status === "ACTIVE" ? "done" : impact?.added_capabilities.length ? "active" : ""}><b>3</b><span>第二人核准<small>提出者不能核准自己</small></span></li>
          <li className={revision?.status === "ACTIVE" ? "done" : canActivate(revision?.status ?? "") ? "active" : ""}><b>4</b><span>啟用版本<small>舊版本保留，使用者重新授權</small></span></li>
        </ol>
        {revision && !impact && <button className="button secondary full" onClick={preview} disabled={busy}>預覽影響</button>}
        {impact && impactSummary && <div className={`impact-summary ${impactSummary.tone}`}><strong>{impactSummary.title}</strong><p>{impactSummary.detail}</p>{impact.added_capabilities.map((code) => <span key={code}>＋ {capabilityLabel(code)}</span>)}{impact.removed_capabilities.map((code) => <span key={code}>－ {capabilityLabel(code)}</span>)}</div>}
        {revision?.status === "PENDING_APPROVAL" && <div className="approval-box"><p>請先在上方把 Token 換成第二位管理員的 Token，再按「驗證並載入角色」；後端會拒絕提出者核准自己的申請。</p><label>核准原因<textarea value={approvalReason} onChange={(e) => setApprovalReason(e.target.value)} rows={3} /></label><button className="button warning full" onClick={approve} disabled={busy}>由第二位管理員核准</button></div>}
        {revision && canActivate(revision.status) && <button className="button primary full" onClick={activate} disabled={busy}>啟用這個角色版本</button>}
        {revision?.status === "ACTIVE" && <div className="active-stamp"><span>已啟用</span><small>{revision.role_code}</small></div>}
      </aside>
    </section> : <section className="assignment-workspace">
      <form className="assignment-form" onSubmit={assign}>
        <div className="section-heading"><span>把角色交給一個人</span><strong>有期限更安全</strong></div>
        <div className="field-grid">
          <label>客戶 UUID<input value={assignment.tenantId} onChange={(e) => setAssignment({ ...assignment, tenantId: e.target.value })} required /></label>
          <label>人員 UUID<input value={assignment.principalId} onChange={(e) => setAssignment({ ...assignment, principalId: e.target.value })} required /></label>
          <label>已啟用角色代碼<input value={assignment.roleCode} onChange={(e) => setAssignment({ ...assignment, roleCode: e.target.value })} required /></label>
          <label>站點 UUID（選填）<input value={assignment.siteId} onChange={(e) => setAssignment({ ...assignment, siteId: e.target.value })} /></label>
          <label>有效期限（選填）<input type="datetime-local" value={assignment.validUntil} onChange={(e) => setAssignment({ ...assignment, validUntil: e.target.value })} /></label>
        </div>
        <label className="reason-field">指派原因<textarea rows={3} value={assignment.reason} onChange={(e) => setAssignment({ ...assignment, reason: e.target.value })} /></label>
        <button className="button primary" disabled={busy}>指派角色</button>
      </form>
      <aside className="assignment-result"><div className="section-heading"><span>最近一次指派</span><strong>{assignmentResult?.status ?? "—"}</strong></div>
        {!assignmentResult ? <div className="empty-state large"><b>還沒有指派結果</b><span>指派成功後，這裡會顯示可稽核的編號與範圍。</span></div> : <><dl><dt>指派編號</dt><dd>{assignmentResult.id}</dd><dt>人員</dt><dd>{assignmentResult.principal_id}</dd><dt>角色 ID</dt><dd>{assignmentResult.role_id}</dd><dt>站點</dt><dd>{assignmentResult.site_id ?? "整個客戶"}</dd></dl>{assignmentResult.status === "active" && <div className="approval-box"><label>撤銷原因<textarea rows={3} value={revokeReason} onChange={(e) => setRevokeReason(e.target.value)} /></label><button className="button danger full" onClick={revoke} disabled={busy}>撤銷這次指派</button></div>}</>}
      </aside>
    </section>}</>}</> : <section className="signed-out-state" aria-labelledby="signed-out-title">
      <span>01</span><div><h2 id="signed-out-title">先確認你是誰</h2><p>貼入測試環境的短效 Token。後端確認客戶、角色與站點範圍後，角色管理工具才會開啟。</p></div>
    </section>}
  </main>;
}
