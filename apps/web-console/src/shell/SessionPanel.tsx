import type { CurrentUser } from "./model";
import { scopeSummary } from "./model";
import { t, type Locale } from "../i18n/catalog";

type Props = {
  token: string;
  tokenNotice: string;
  currentUser: CurrentUser | null;
  busy: boolean;
  locale: Locale;
  onTokenChange: (token: string) => void;
  onConnect: () => void;
  onLogout: () => void;
};

export function SessionPanel({ token, tokenNotice, currentUser, busy, locale, onTokenChange, onConnect, onLogout }: Props) {
  return <>
    <section className="connection-panel" aria-labelledby="connection-title">
      <div><h2 id="connection-title">{currentUser ? t(locale, "session.heading.loggedIn") : t(locale, "session.heading.connecting")}</h2><p>{tokenNotice}{t(locale, "session.tokenNoticeSuffix")}</p></div>
      <div className="same-origin-note"><strong>{t(locale, "session.secureConnection")}</strong><span>{t(locale, "session.sameOriginNote")}</span></div>
      <label>{t(locale, "session.tokenLabel")}<input type="password" autoComplete="off" value={token} onChange={(event) => onTokenChange(event.target.value)} placeholder={t(locale, "session.tokenPlaceholder")} /></label>
      <div className="session-actions">
        <button className="button primary" onClick={onConnect} disabled={busy}>{busy ? t(locale, "session.action.verifying") : currentUser ? t(locale, "session.action.reverify") : t(locale, "session.action.verify")}</button>
        {currentUser && <button className="button ghost" onClick={onLogout} disabled={busy}>{t(locale, "session.action.logout")}</button>}
      </div>
    </section>
    {currentUser && <section className="session-summary" aria-label={t(locale, "session.summary.ariaLabel")}>
      <div><span>{t(locale, "session.summary.user")}</span><strong>{currentUser.display_name}</strong></div>
      <div><span>{t(locale, "session.summary.tenant")}</span><strong title={currentUser.tenant_id}>{currentUser.tenant_id.slice(0, 8)}…</strong></div>
      <div><span>{t(locale, "session.summary.role")}</span><strong>{currentUser.roles.length ? currentUser.roles.join("、") : t(locale, "session.summary.roleUnassigned")}</strong></div>
      <div><span>{t(locale, "session.summary.siteScope")}</span><strong>{scopeSummary(currentUser)}</strong></div>
    </section>}
  </>;
}
