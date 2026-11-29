import { useEffect, useState } from "react";
import { Panel } from "./Cinema";

const API = "http://localhost:8000";
type Gauge = { name: string; used: number; limit: number; unit: string; pct: number };
type Status = { mode: string; halted: boolean; gauges: Gauge[]; fixed_rules: { min_stop_pct: number; max_stop_pct: number; min_reward_risk: number } };
type Check = { id: string; label: string; ok: boolean; level: "block" | "warn"; detail: string };
type Res = { approved: boolean; qty: number; risk_amount: number; value: number; checks: Check[] };
const fmt = (g: Gauge) => g.unit === "₹" ? `₹${Math.round(g.used).toLocaleString("en-IN")} of ₹${Math.round(g.limit).toLocaleString("en-IN")}` : `${g.used} of ${g.limit}`;

export default function Risk({ token, tick }: { token: string; tick: string }) {
  const [st, setSt] = useState<Status | null>(null); const [err, setErr] = useState("");
  const [f, setF] = useState({ symbol: "", entry: "", stop_loss: "", target: "" });
  const [res, setRes] = useState<Res | null>(null); const [busy, setBusy] = useState(false);
  const head = { "Content-Type": "application/json", Authorization: `Bearer ${token}` };

  useEffect(() => {
    let live = true;
    fetch(API + "/risk/status", { headers: head }).then(r => r.ok ? r.json() : Promise.reject()).then(b => { if (live) { setSt(b); setErr(""); } })
      .catch(() => { if (live) setErr("Could not load risk status."); });
    return () => { live = false; };
  }, [token, tick]);   // eslint-disable-line react-hooks/exhaustive-deps

  async function check() {
    setBusy(true); setErr(""); setRes(null);
    try {
      const r = await fetch(API + "/risk/check", { method: "POST", headers: head, body: JSON.stringify({ symbol: f.symbol, entry: +f.entry, stop_loss: +f.stop_loss, target: +f.target }) });
      const b = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof b.detail === "string" ? b.detail : "Enter a symbol and three prices above zero");
      setRes(b);
    } catch (e) { setErr((e as Error).message === "Failed to fetch" ? "Cannot reach the backend." : (e as Error).message); }
    setBusy(false);
  }

  return (
    <Panel d={1000} className="space-y-3">
      <div><h2 className="font-medium">Risk engine</h2>
        <p className="text-xs text-slate-400">Every order, paper now and live later, must pass these rules before anything happens. They are plain fixed rules, not AI. Nothing here places an order.</p></div>
      {st?.halted && <p className="text-rose-400 text-sm">Daily loss limit reached: new orders are blocked for the rest of today.</p>}
      {err && <p className="text-rose-400 text-sm">{err}</p>}
      {st && (
        <div className="grid sm:grid-cols-2 lg:grid-cols-5 gap-3">
          {st.gauges.map(g => (
            <div key={g.name}>
              <p className="text-xs text-slate-400">{g.name}</p>
              <p className="text-sm">{fmt(g)}</p>
              <div className="h-1.5 rounded bg-white/10 mt-1 overflow-hidden"><div className={`h-full ${g.pct >= 100 ? "bg-rose-400" : g.pct >= 70 ? "bg-amber-300" : "bg-emerald-400"}`} style={{ width: `${Math.min(100, g.pct)}%` }} /></div>
            </div>))}
        </div>)}
      {st && <p className="text-xs text-slate-400">Fixed rules: stop-loss 0.5% to 15% below entry; reward at least {st.fixed_rules.min_reward_risk} times the risk; no borrowed money; long trades only. Change your own limits under Risk settings.</p>}

      <form className="flex flex-wrap items-end gap-2" onSubmit={e => { e.preventDefault(); check(); }}>
        <span className="text-sm text-slate-300 mr-2">Try an order first</span>
        {(["symbol", "entry", "stop_loss", "target"] as const).map(k => (
          <input key={k} className="w-28 p-2 rounded" aria-label={k.replace("_", " ")} placeholder={k.replace("_", " ")} value={f[k]} onChange={e => setF({ ...f, [k]: e.target.value })} />))}
        <button className="px-4 py-2 rounded border border-white/20 text-slate-200 disabled:opacity-50" disabled={busy}>{busy ? "Checking…" : "Check against rules"}</button>
      </form>
      {res && (
        <div className="space-y-1">
          <p className={`text-sm font-medium ${res.approved ? "text-emerald-400" : "text-rose-400"}`}>
            {res.approved ? `Approved: ${res.qty} shares, risking about ₹${Math.round(res.risk_amount).toLocaleString("en-IN")}` : "Blocked"}</p>
          <ul className="text-sm space-y-0.5">
            {res.checks.map(c => (
              <li key={c.id} className={c.ok ? "text-slate-400" : c.level === "warn" ? "text-amber-300" : "text-rose-400"}>
                {c.ok ? "✓" : c.level === "warn" ? "!" : "✗"} {c.label}: {c.detail}</li>))}
          </ul>
        </div>)}
    </Panel>
  );
}
