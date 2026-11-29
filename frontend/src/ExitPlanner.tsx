import { useState } from "react";

const API = "http://localhost:8000";
type Plan = {
  entry: number; stop: number; stop_why: string; target: number; target_why: string; target_rule: string;
  risk_per_share: number; reward_per_share: number; risk_pct: number; reward_pct: number; reward_risk: number;
  notes: string[]; risk_rule_issues: string[]; ok_for_order: boolean; atr?: number;
};
const STOPS = [
  ["or-mid", "Opening-range midpoint (default)"], ["or-low", "Opening-range low"], ["price", "My own price"],
  ["pct", "Percent under the entry"], ["atr", "ATR multiple (daily ATR 14)"],
] as const;
const TARGETS = [["2", "2R (default)"], ["1", "1R"], ["custom-r", "Other multiple of the risk (R)"], ["price", "Target price"]] as const;
const box = "bg-white/10 p-2 rounded w-full";
const num = (s: string) => (s.trim() === "" ? undefined : +s);

/** Works out the stop and the target from the entry, and fills them into the trade ticket. It places nothing. */
export default function ExitPlanner({ token, symbol, entry, onApply }: { token: string; symbol: string; entry: string; onApply: (stop: string, target: string) => void }) {
  const [stopRule, setStopRule] = useState<string>("or-mid"); const [stopValue, setStopValue] = useState("");
  const [orHigh, setOrHigh] = useState(""); const [orLow, setOrLow] = useState("");
  const [tgt, setTgt] = useState("2"); const [tgtValue, setTgtValue] = useState("");
  const [plan, setPlan] = useState<Plan | null>(null); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);

  const run = async () => {
    setErr(""); setPlan(null);
    if (!(+entry > 0)) { setErr("Enter the entry price first."); return; }
    const byPrice = tgt === "price", rMult = tgt === "custom-r" ? num(tgtValue) : +tgt;
    if (byPrice ? num(tgtValue) == null : rMult == null) { setErr(byPrice ? "Enter the target price." : "Enter the reward multiple (for example 3 for 3R)."); return; }
    setBusy(true);
    try {
      const r = await fetch(API + "/plan/exit", {
        method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({
          symbol: symbol.trim() || undefined, entry: +entry, stop_rule: stopRule,
          stop_value: stopRule === "or-mid" || stopRule === "or-low" ? undefined : num(stopValue),
          or_high: num(orHigh), or_low: num(orLow),
          target_rule: byPrice ? "price" : "r", target_value: byPrice ? num(tgtValue) : rMult,
        }),
      });
      const b = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof b.detail === "string" ? b.detail : b.detail?.[0]?.msg ?? "Could not plan the exit");
      setPlan(b); onApply(String(b.stop), String(b.target));
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  const needsRange = stopRule === "or-mid" || stopRule === "or-low";
  const valueHint = stopRule === "price" ? "stop price" : stopRule === "pct" ? "% under entry, e.g. 2" : "ATR multiple, e.g. 1.5";
  return (
    <details className="border border-white/10 rounded p-2 text-sm">
      <summary className="cursor-pointer text-slate-300">Plan the exit (stop and target)</summary>
      <div className="space-y-2 mt-2">
        <label className="block text-slate-400">Stop
          <select className={box} value={stopRule} onChange={e => { setStopRule(e.target.value); setPlan(null); }}>
            {STOPS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
          </select></label>
        {needsRange && <div className="grid grid-cols-2 gap-2">
          <input className={box} placeholder="range high" value={orHigh} onChange={e => setOrHigh(e.target.value)} />
          <input className={box} placeholder="range low" value={orLow} onChange={e => setOrLow(e.target.value)} />
        </div>}
        {!needsRange && <input className={box} placeholder={valueHint} value={stopValue} onChange={e => setStopValue(e.target.value)} />}
        <label className="block text-slate-400">Target
          <select className={box} value={tgt} onChange={e => { setTgt(e.target.value); setPlan(null); }}>
            {TARGETS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
          </select></label>
        {(tgt === "custom-r" || tgt === "price") && <input className={box} placeholder={tgt === "price" ? "target price" : "R multiple, e.g. 3"} value={tgtValue} onChange={e => setTgtValue(e.target.value)} />}
        <button type="button" disabled={busy} onClick={run} className="w-full border border-slate-500 rounded p-2 disabled:opacity-50">{busy ? "Planning…" : "Plan exit and fill stop and target"}</button>
        {err && <p className="text-rose-400">{err}</p>}
        {plan && <div className="space-y-1 text-slate-300">
          <p>Stop <b>{plan.stop}</b>: {plan.stop_why}.</p>
          <p>Target <b>{plan.target}</b> ({plan.target_rule}): {plan.target_why}.</p>
          <p>Risk {plan.risk_per_share} a share ({plan.risk_pct}% of the entry). Reward {plan.reward_per_share} ({plan.reward_pct}%). Reward:risk <b>{plan.reward_risk}</b>.</p>
          {plan.risk_rule_issues.map(s => <p key={s} className="text-amber-300">The risk rules would block this order: {s}</p>)}
          <p className="text-slate-400">Stop and target are filled into the ticket above.{plan.ok_for_order && <span className="text-emerald-400"> The risk rules accept this plan.</span>}</p>
          {plan.notes.map(s => <p key={s} className="text-xs text-slate-500">{s}</p>)}
        </div>}
        <p className="text-xs text-slate-500">For planning and paper trading only, not financial advice. Long trades only.</p>
      </div>
    </details>
  );
}
