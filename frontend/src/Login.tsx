import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { cssVars } from "./Cinema";
import Scene from "./Scene";

const API = "http://localhost:8000";
const SEEN = "tn-intro-seen";
const Ic = ({ children, className = "ic" }: { children: ReactNode; className?: string }) => (
  <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
);

export default function Login({ onToken }: { onToken: (t: string) => void }) {
  const [email, setEmail] = useState(""); const [pw, setPw] = useState("");
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false); const [leaving, setLeaving] = useState(false);
  const [skip, setSkip] = useState(false); const [show, setShow] = useState(false);
  const [mode, setMode] = useState<"login" | "forgot" | "reset">("login"); const [code, setCode] = useState(""); const [info, setInfo] = useState("");
  const [fast] = useState(() => { try { return sessionStorage.getItem(SEEN) === "1"; } catch { return false; } });   // repeat visits get a shorter intro
  const [scale, setScale] = useState(1);

  useEffect(() => { try { sessionStorage.setItem(SEEN, "1"); } catch { /* ignore */ } }, []);
  useEffect(() => {
    const fit = () => setScale(Math.max(0.45, Math.min(1, (window.innerHeight - 200) / 540, (window.innerWidth - 24) / 760)));
    fit(); window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, []);

  async function go(register: boolean) {
    setErr(""); setBusy(true);
    try {
      const r = register
        ? await fetch(API + "/auth/register", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password: pw }) })
        : await fetch(API + "/auth/login", { method: "POST", body: new URLSearchParams({ username: email, password: pw }) });
      const b = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof b.detail === "string" ? b.detail : "Check your email and a password of at least 10 characters");
      setLeaving(true);                                         // a short exit, then the dashboard takes over
      setTimeout(() => onToken(b.token ?? b.access_token), 700);
    } catch (e) {
      const m = (e as Error).message;
      setErr(m === "Failed to fetch" ? "Cannot reach the TradeNova backend. Check that its window is still open, then try again." : m);
      setBusy(false);
    }
  }
  async function post(path: string, body: object) {
    const r = await fetch(API + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const b = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof b.detail === "string" ? b.detail : b.detail?.[0]?.msg ?? "Something went wrong");
    return b;
  }
  const fail = (e: unknown) => { const m = (e as Error).message; setErr(m === "Failed to fetch" ? "Cannot reach the TradeNova backend. Check that its window is still open, then try again." : m); };
  async function sendCode() {
    setErr(""); setInfo(""); setBusy(true);
    try { const b = await post("/auth/forgot", { email }); setInfo(b.message); setCode(""); setPw(""); setMode("reset"); } catch (e) { fail(e); }
    setBusy(false);
  }
  async function resetPw() {
    setErr(""); setInfo(""); setBusy(true);
    try { await post("/auth/reset", { email, code, new_password: pw }); setPw(""); setCode(""); setMode("login"); setInfo("Password changed. Sign in with your new password."); } catch (e) { fail(e); }
    setBusy(false);
  }
  const switchTo = (m: "login" | "forgot" | "reset") => { setMode(m); setErr(""); setInfo(""); setPw(""); setCode(""); };
  const submit = (e: FormEvent) => { e.preventDefault(); if (mode === "login") go(false); else if (mode === "forgot") sendCode(); else resetPw(); };

  return (
    <>
      <main className={`tn-login-main${fast ? " fast" : ""}${skip ? " skip" : ""}${leaving ? " leaving" : ""}`}>
        <div className="tn-brandrow">
          <svg className="tn-logo" viewBox="0 0 48 40" fill="none" aria-hidden="true">
            <defs><linearGradient id="tnLogo" x1="0" x2="1"><stop offset="0" stopColor="#b98cff" /><stop offset="1" stopColor="#5fd8ff" /></linearGradient></defs>
            <path d="M3 34 L17 20 L25 27 L43 7" stroke="url(#tnLogo)" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" /><path d="M31 6 H44 V19" stroke="url(#tnLogo)" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <h1 className="tn-title tn-serif" aria-label="TradeNova">
            {"TradeNova".split("").map((c, i) => <span key={i} aria-hidden="true" style={cssVars({ "--i": i })}>{c}</span>)}
          </h1>
        </div>
        <p className="tn-tag">Smarter trades. Brighter future.</p>
        <div className="tn-stagewrap" style={{ width: 760 * scale, height: 540 * scale }}>
          <div className="tn-stage" style={{ transform: `scale(${scale})` }}>
            <Scene>
              <form className="tn-glass" onSubmit={submit}>
                {mode === "login" && <div className="tn-avatar" aria-hidden="true"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><circle cx="12" cy="8" r="4" /><path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7" /></svg></div>}
                <h2 className="tn-serif tn-welcome">{mode === "login" ? "Welcome back" : mode === "forgot" ? "Forgot password?" : "Enter your code"}</h2>
                <p className="tn-sub">{mode === "login" ? "Sign in to continue to paper trading" : mode === "forgot" ? "We will email you a 6-digit code" : "Check your email, then choose a new password"}</p>
                <div className="tn-field"><Ic><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 7l9 6 9-6" /></Ic>
                  <input aria-label="Email" placeholder="Email" autoComplete="username" value={email} onChange={e => setEmail(e.target.value)} /></div>
                {mode === "reset" && <div className="tn-field"><Ic><rect x="3" y="6" width="18" height="12" rx="2" /><path d="M7 12h.01M12 12h.01M17 12h.01" /></Ic>
                  <input aria-label="6-digit code" placeholder="6-digit code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={e => setCode(e.target.value.replace(/\D/g, ""))} /></div>}
                {mode !== "forgot" && (
                <div className="tn-field pw"><Ic><rect x="5" y="11" width="14" height="9" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></Ic>
                  <input aria-label={mode === "reset" ? "New password" : "Password"} placeholder={mode === "reset" ? "New password (10+ characters)" : "Password"} type={show ? "text" : "password"} autoComplete={mode === "reset" ? "new-password" : "current-password"} value={pw} onChange={e => setPw(e.target.value)} />
                  <button type="button" className="tn-eye" aria-label={show ? "Hide password" : "Show password"} onClick={() => setShow(!show)}>
                    <Ic className="w-5 h-5">{show ? <><path d="M3 3l18 18" /><path d="M10.6 6.2A9.8 9.8 0 0 1 12 6c5 0 8.5 4 9.5 6-.4.8-1.3 2.1-2.7 3.3M6.6 7.6C4.5 9 3.2 11 2.5 12c1 2 4.5 6 9.5 6 1.5 0 2.8-.4 4-.9" /></> : <><path d="M2.5 12C3.5 10 7 6 12 6s8.5 4 9.5 6c-1 2-4.5 6-9.5 6S3.5 14 2.5 12z" /><circle cx="12" cy="12" r="2.8" /></>}</Ic>
                  </button></div>
                )}
                {mode === "login" && <button type="button" className="tn-link" onClick={() => switchTo("forgot")}>Forgot password?</button>}
                {info && <p className="tn-info" role="status">{info}</p>}
                {err && <p className="tn-err" role="alert">{err}</p>}
                {mode === "login" ? (
                  <div className="tn-btns">
                    <button className="tn-btn gold" type="submit" disabled={busy}>Login</button>
                    <button className="tn-btn ghost" type="button" disabled={busy} onClick={() => go(true)}>Create account</button>
                  </div>
                ) : (
                  <div className="tn-btns">
                    <button className="tn-btn gold" type="submit" disabled={busy}>{mode === "forgot" ? "Send code" : "Reset password"}</button>
                    <button className="tn-btn ghost" type="button" disabled={busy} onClick={() => switchTo("login")}>Back</button>
                  </div>
                )}
                {mode === "reset" && <button type="button" className="tn-link" disabled={busy} onClick={sendCode}>Send a new code</button>}
              </form>
            </Scene>
          </div>
        </div>
        <button type="button" className="tn-skip" onClick={() => setSkip(true)}>Skip intro</button>
      </main>
      {leaving && <div className="tn-flash" />}
    </>
  );
}
