import type { CurrentUser } from "./model";
import { scopeSummary } from "./model";

type Props = {
  token: string;
  tokenNotice: string;
  currentUser: CurrentUser | null;
  busy: boolean;
  onTokenChange: (token: string) => void;
  onConnect: () => void;
  onLogout: () => void;
};

export function SessionPanel({ token, tokenNotice, currentUser, busy, onTokenChange, onConnect, onLogout }: Props) {
  return <>
    <section className="connection-panel" aria-labelledby="connection-title">
      <div><h2 id="connection-title">{currentUser ? "目前登入情境" : "連接目前工作階段"}</h2><p>{tokenNotice}，重新整理或登出就會清除。</p></div>
      <div className="same-origin-note"><strong>安全連線</strong><span>API 固定使用目前網站來源，不能改成其他網址。</span></div>
      <label>登入 Token<input type="password" autoComplete="off" value={token} onChange={(event) => onTokenChange(event.target.value)} placeholder="貼上 Bearer Token，不含 Bearer 字樣" /></label>
      <div className="session-actions">
        <button className="button primary" onClick={onConnect} disabled={busy}>{busy ? "驗證中…" : currentUser ? "重新驗證" : "驗證並載入角色"}</button>
        {currentUser && <button className="button ghost" onClick={onLogout} disabled={busy}>登出並清除</button>}
      </div>
    </section>
    {currentUser && <section className="session-summary" aria-label="目前使用者與授權範圍">
      <div><span>目前使用者</span><strong>{currentUser.display_name}</strong></div>
      <div><span>客戶</span><strong title={currentUser.tenant_id}>{currentUser.tenant_id.slice(0, 8)}…</strong></div>
      <div><span>角色</span><strong>{currentUser.roles.length ? currentUser.roles.join("、") : "未指派"}</strong></div>
      <div><span>站點範圍</span><strong>{scopeSummary(currentUser)}</strong></div>
    </section>}
  </>;
}
