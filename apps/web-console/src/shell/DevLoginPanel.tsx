// T11-DEV-LOGIN：指揮中心風「示範帳號一鍵登入」面板（dev-only，旗標 off→404→本面板自動隱藏）。
// 風格對齊 Wilson 2026-11-01 定調：指揮中心會議感＋立體深度＋環狀 HUD＋分割面板。
// 僅做 dev 登入；正式 IdP 另案（DG-IDP-001）。
import { useEffect, useState } from "react";
import { classifyDevLoginProbe, shouldRenderDevLoginPanel } from "./devLoginModel";
import { t, type Locale } from "../i18n/catalog";

type DevUser = { username: string; display_name: string };

type Props = {
  busy: boolean;
  locale: Locale;
  onToken: (token: string, username: string) => void;
};

type Status =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "disabled" } // 404：後端旗標 off
  | { kind: "ready"; users: DevUser[] }
  | { kind: "error"; message: string };

export function DevLoginPanel({ busy, locale, onToken }: Props) {
  const [status, setStatus] = useState<Status>({ kind: "idle" });
  const [pending, setPending] = useState<string | null>(null);

  useEffect(() => {
    let aborted = false;
    setStatus({ kind: "loading" });
    fetch("/v1/auth/dev-login/users", { headers: { Accept: "application/json" } })
      .then(async (res) => {
        if (aborted) return;
        const ct = res.headers.get("content-type") || "";
        const probe = classifyDevLoginProbe(res.status, ct);
        if (probe === "disabled") { setStatus({ kind: "disabled" }); return; }
        if (probe === "error") {
          setStatus({ kind: "error", message: `${t(locale, "devLogin.error.probeFailed")}（${res.status}）` });
          return;
        }
        const data = (await res.json()) as { users?: DevUser[] };
        setStatus({ kind: "ready", users: data.users ?? [] });
      })
      .catch(() => { if (!aborted) setStatus({ kind: "error", message: t(locale, "devLogin.error.backendUnreachable") }); });
    return () => { aborted = true; };
  }, []);

  async function pick(username: string) {
    setPending(username);
    try {
      const res = await fetch("/v1/auth/dev-login", {
        method: "POST",
        headers: { Accept: "application/json", "Content-Type": "application/json" },
        body: JSON.stringify({ username }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { detail?: string };
        setStatus({ kind: "error", message: body.detail || `${t(locale, "devLogin.error.loginFailed")}（${res.status}）` });
        return;
      }
      const data = (await res.json()) as { token: string };
      onToken(data.token, username);
    } catch {
      setStatus({ kind: "error", message: t(locale, "devLogin.error.backendUnreachable") });
    } finally {
      setPending(null);
    }
  }

  if (!shouldRenderDevLoginPanel(status.kind)) return null;

  return (
    <section className="cmd-login" aria-labelledby="cmd-login-title">
      <div className="cmd-login__hud" aria-hidden="true">
        <svg viewBox="0 0 220 220" width="100%" height="100%">
          <defs>
            <radialGradient id="hud-glow" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#00f0ff" stopOpacity="0.35" />
              <stop offset="60%" stopColor="#00f0ff" stopOpacity="0.05" />
              <stop offset="100%" stopColor="#00f0ff" stopOpacity="0" />
            </radialGradient>
          </defs>
          <circle cx="110" cy="110" r="104" fill="url(#hud-glow)" />
          <circle cx="110" cy="110" r="104" fill="none" stroke="#1dd3ff" strokeWidth="1" opacity="0.55" />
          <circle cx="110" cy="110" r="78" fill="none" stroke="#1dd3ff" strokeWidth="0.6" opacity="0.4" />
          <circle cx="110" cy="110" r="52" fill="none" stroke="#1dd3ff" strokeWidth="0.6" opacity="0.3" />
          <circle cx="110" cy="110" r="26" fill="none" stroke="#1dd3ff" strokeWidth="0.6" opacity="0.25" />
          <line x1="110" y1="6" x2="110" y2="214" stroke="#1dd3ff" strokeWidth="0.4" opacity="0.25" />
          <line x1="6" y1="110" x2="214" y2="110" stroke="#1dd3ff" strokeWidth="0.4" opacity="0.25" />
          <path d="M 110 110 L 110 10 A 100 100 0 0 1 196 160 Z" fill="#1dd3ff" opacity="0.08" />
          <circle cx="110" cy="110" r="3" fill="#1dd3ff" />
          <text x="110" y="200" fontSize="9" fill="#8ad7ea" textAnchor="middle" opacity="0.7" fontFamily="ui-monospace,SFMono-Regular,Menlo,monospace">AUTH SECTOR · READY</text>
        </svg>
      </div>
      <div className="cmd-login__body">
        <div className="cmd-login__header">
          <span className="cmd-login__badge">{t(locale, "devLogin.badge")}</span>
          <h2 id="cmd-login-title">{t(locale, "devLogin.title")}</h2>
          <p>{t(locale, "devLogin.hint.line1")}<br />
            {t(locale, "devLogin.hint.line2")}</p>
        </div>
        {status.kind === "loading" && <div className="cmd-login__wait">{t(locale, "devLogin.scanning")}</div>}
        {status.kind === "error" && <div className="cmd-login__err">⚠ {status.message}</div>}
        {status.kind === "ready" && (
          <ul className="cmd-login__roster">
            {status.users.map((u) => (
              <li key={u.username}>
                <button
                  type="button"
                  className="cmd-login__pick"
                  onClick={() => pick(u.username)}
                  disabled={busy || pending !== null}
                >
                  <span className="cmd-login__pick-tag">{u.username}</span>
                  <span className="cmd-login__pick-name">{u.display_name}</span>
                  <span className="cmd-login__pick-arrow">{pending === u.username ? "…" : "⟶"}</span>
                </button>
              </li>
            ))}
            {status.users.length === 0 && <li className="cmd-login__empty">{t(locale, "devLogin.empty")}</li>}
          </ul>
        )}
      </div>
    </section>
  );
}
