import { useEffect, useState } from "react";
import { Panel } from "./Cinema";

const API = "http://localhost:8000";
type Status = { state: "connected" | "not_connected" | "not_verified"; message: string };
type Margin = { clear_cash: number | null; net_margin_used: number | null; charges: number | null; cnc_available: number | null; mis_available: number | null };
type Holding = { symbol: string; qty: number | null; avg_price: number | null };
type Position = { symbol: string; product: string; qty: number | null; net_price: number | null; realised_pnl: number | null };
type Folio = { margin: Margin; holdings: Holding[]; positions: Position[] };
const inr = (n: number | null | undefined) => (n == null ? "–" : (n < 0 ? "-₹" : "₹") + Math.abs(n).toLocaleString("en-IN", { maximumFractionDigits: 2 }));
const tone = (n: number | null | undefined) => (n == null || n === 0 ? "" : n > 0 ? "text-emerald-400" : "text-rose-400");

export default function Broker({ token }: { token: string }) {
  const [st, setSt] = useState<Status | null>(null); const [folio, setFolio] = useState<Folio | null>(null);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const head = { Authorization: `Bearer ${token}` };

  useEffect(() => {
    fetch(API + "/broker/status", { headers: head }).then(r => r.ok ? r.json() : Promise.reject()).then(setSt).catch(() => setErr("Could not load Groww status."));
  }, [token]);   // eslint-disable-line react-hooks/exhaustive-deps

  async function connect() {
    setBusy(true); setErr("");
    try {
      const r = await fetch(API + "/broker/portfolio", { headers: head });
      const b = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof b.detail === "string" ? b.detail : "Could not read your Groww account");
      setSt({ state: b.state, message: b.message }); setFolio({ margin: b.margin, holdings: b.holdings, positions: b.positions });
    } catch (e) {
      setFolio(null); setErr((e as Error).message === "Failed to fetch" ? "Cannot reach the TradeNova backend." : (e as Error).message);
      fetch(API + "/broker/status", { headers: head }).then(r => r.ok ? r.json() : null).then(s => s && setSt(s)).catch(() => undefined);
    }
    setBusy(false);
  }
  const dot = st?.state === "connected" ? "bg-emerald-400" : st?.state === "not_verified" ? "bg-amber-300" : "bg-slate-500";

  return (
    <Panel d={1020} className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <div className="mr-auto"><h2 className="font-medium">Groww account <span className="text-xs text-slate-400 font-normal">read-only</span></h2>
          <p className="text-xs text-slate-400">Reads your balance, holdings and today's positions through Groww's official API. TradeNova cannot place, change or cancel any order on Groww yet. Your key and secret stay in a file on this computer.</p></div>
        <span className="flex items-center gap-2 text-sm"><span className={`inline-block w-2 h-2 rounded-full ${dot}`} />{st ? st.message : "Checking…"}</span>
        <button className="tn-cta px-4 py-2 disabled:opacity-50" disabled={busy} onClick={connect}>{busy ? "Connecting…" : folio ? "Refresh" : "Connect"}</button>
      </div>
      {err && <p className="text-rose-400 text-sm">{err}</p>}
      {folio && (
        <div className="space-y-4">
          <div className="tn-stats">
            {([["Cash available", folio.margin.clear_cash], ["Margin used", folio.margin.net_margin_used], ["Buy-and-hold limit (CNC)", folio.margin.cnc_available], ["Intraday limit (MIS)", folio.margin.mis_available], ["Charges", folio.margin.charges]] as const).map(([l, v]) => (
              <div key={l} className="tn-stat"><p className="text-xs text-slate-400">{l}</p><p className="text-lg">{inr(v)}</p></div>))}
          </div>
          <div className="grid md:grid-cols-2 gap-6">
            <div><h3 className="text-sm font-medium mb-1">Holdings ({folio.holdings.length})</h3>
              {folio.holdings.length === 0 ? <p className="text-sm text-slate-400">No holdings.</p> :
                <table className="w-full text-sm"><thead><tr className="text-left text-xs text-slate-400"><th>Symbol</th><th>Qty</th><th>Avg price</th></tr></thead>
                  <tbody>{folio.holdings.map(h => <tr key={h.symbol} className="border-t border-white/10"><td className="py-1">{h.symbol}</td><td>{h.qty}</td><td>{inr(h.avg_price)}</td></tr>)}</tbody></table>}</div>
            <div><h3 className="text-sm font-medium mb-1">Positions today ({folio.positions.length})</h3>
              {folio.positions.length === 0 ? <p className="text-sm text-slate-400">No positions today.</p> :
                <table className="w-full text-sm"><thead><tr className="text-left text-xs text-slate-400"><th>Symbol</th><th>Product</th><th>Qty</th><th>Net price</th><th>Realised P&amp;L</th></tr></thead>
                  <tbody>{folio.positions.map(p => <tr key={p.symbol + p.product} className="border-t border-white/10"><td className="py-1">{p.symbol}</td><td>{p.product}</td><td>{p.qty}</td><td>{inr(p.net_price)}</td><td className={tone(p.realised_pnl)}>{inr(p.realised_pnl)}</td></tr>)}</tbody></table>}</div>
          </div>
          <p className="text-xs text-slate-400">This is your real Groww account, shown as Groww reports it. It is separate from the paper trades above.</p>
        </div>)}
      {!folio && st?.state === "not_connected" && <p className="text-sm text-slate-400">To connect: get an API key and secret from Groww's Trade API page, then run <code>setup_groww.ps1</code> from the TradeNova folder and restart TradeNova.</p>}
    </Panel>
  );
}
