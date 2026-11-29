import { Fragment, useState } from "react";
import { Panel } from "./Cinema";

const API = "http://localhost:8000";
type Trade = { n: number; signal_date: string; entry_date: string; exit_date: string; entry: number; exit: number; qty: number; stop_loss: number; target: number;
  pnl: number; pnl_pct: number; r_multiple: number | null; bars: number; reason: string; confidence: number; still_open: boolean };
type M = { trades: number; wins: number; losses: number; win_rate: number | null; total_pnl: number; return_pct: number; avg_win: number | null; avg_loss: number | null;
  largest_win: number | null; largest_loss: number | null; profit_factor: number | null; expectancy: number | null; avg_r: number | null; max_drawdown: number;
  max_drawdown_pct: number; avg_bars_held: number | null; time_in_market_pct: number; skipped_gap: number; skipped_size: number; buy_hold_pnl: number | null; buy_hold_pct: number };
type Res = { params: { capital: number }; tested_from: string; tested_to: string; bars_tested: number; metrics: M; trades: Trade[]; equity: { date: string; equity: number }[] };
type Half = { trades: number; pnl: number | null; win_rate: number | null; profit_factor: number | null };
type Verdict = { label: "Candidate" | "Not yet"; passed: number; total: number; checks: { ok: boolean; text: string }[] };
type Today = { action: "BUY" | "SELL" | "HOLD"; confidence: number; strength: string; entry: number | null; stop_loss: number | null; target: number | null; risk_reward: number | null; price: number; as_of: string };
type Row = { symbol: string; error?: string; result?: Res & { halves: { split_date: string; first: Half; second: Half } }; verdict?: Verdict; today?: Today };
type Out = { source: string; version: string; period: string; assumptions: { capital: number; risk_pct: number; max_order_value: number; cost_pct: number; slippage_pct: number };
  shortlist: string[]; rows: Row[]; combined: { symbols_tested: number; trades: number; wins: number; win_rate: number | null; total_pnl: number; profit_factor: number | null; buy_hold_pnl: number } };

const inr = (n: number | null | undefined) => (n == null ? "–" : (n < 0 ? "-₹" : "₹") + Math.abs(n).toLocaleString("en-IN", { maximumFractionDigits: 0 }));
const tone = (n: number | null | undefined) => (n == null || n === 0 ? "" : n > 0 ? "text-emerald-400" : "text-rose-400");

function Curve({ pts, base }: { pts: { date: string; equity: number }[]; base: number }) {
  const [hover, setHover] = useState<number | null>(null);
  if (pts.length < 2) return null;
  const W = 800, H = 220, P = 8;
  const lo = Math.min(base, ...pts.map(p => p.equity)), hi = Math.max(base, ...pts.map(p => p.equity)), span = hi - lo || 1;
  const x = (i: number) => P + (i / (pts.length - 1)) * (W - 2 * P), y = (v: number) => H - P - ((v - lo) / span) * (H - 2 * P);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p.equity).toFixed(1)}`).join("");
  const h = hover != null ? pts[hover] : null;
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-56 touch-none" role="img" aria-label="Equity curve"
        onPointerMove={e => { const r = e.currentTarget.getBoundingClientRect(); setHover(Math.max(0, Math.min(pts.length - 1, Math.round(((e.clientX - r.left) / r.width * W - P) / (W - 2 * P) * (pts.length - 1))))); }}
        onPointerLeave={() => setHover(null)}>
        <defs><linearGradient id="btFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#33e0f0" stopOpacity=".28" /><stop offset="1" stopColor="#8b3dff" stopOpacity="0" /></linearGradient></defs>
        <line x1={P} x2={W - P} y1={y(base)} y2={y(base)} stroke="rgba(231,227,247,.35)" strokeDasharray="4 5" />
        <path d={`${d}L${x(pts.length - 1)} ${H - P}L${x(0)} ${H - P}Z`} fill="url(#btFill)" />
        <path d={d} fill="none" stroke="#5fd8ff" strokeWidth="2" strokeLinejoin="round" />
        {hover != null && <><line x1={x(hover)} x2={x(hover)} y1={P} y2={H - P} stroke="rgba(255,255,255,.4)" /><circle cx={x(hover)} cy={y(pts[hover].equity)} r="4" fill="#fff" /></>}
      </svg>
      <div className="flex justify-between text-xs text-slate-400 tabular-nums">
        <span>{pts[0].date}</span>
        <span>{h ? `${h.date}: ${inr(h.equity)} (${h.equity >= base ? "+" : ""}${inr(h.equity - base)})` : `Dashed line = starting capital ${inr(base)}. Hover the curve for values.`}</span>
        <span>{pts[pts.length - 1].date}</span>
      </div>
    </div>
  );
}

const Cell = ({ label, value, cls = "", hint }: { label: string; value: string; cls?: string; hint?: string }) => (
  <div className="tn-stat" title={hint}><div className="text-xs text-slate-400">{label}</div><div className={`text-lg tabular-nums ${cls}`}>{value}</div></div>
);

export default function Backtest({ token, watch }: { token: string; watch: string[] }) {
  const [period, setPeriod] = useState("5y"); const [cost, setCost] = useState("0.15"); const [slip, setSlip] = useState("0.05");
  const [out, setOut] = useState<Out | null>(null); const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const [sel, setSel] = useState(""); const [all, setAll] = useState(false); const [showAll, setShowAll] = useState(false); const [why, setWhy] = useState("");

  type Half = { trades: number; pnl: number; profit_factor: number | null };
  type Var = { name: string; error?: string; version: string; stocks_tested: number; stocks_profitable: number; candidates: number; older: Half; newer: Half; total_pnl: number; trades: number };
  const [cmp, setCmp] = useState<Var[] | null>(null); const [cbusy, setCbusy] = useState(false);
  async function compare() {
    setCbusy(true); setErr("");
    try {
      const r = await fetch(API + "/backtest/compare", { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({ period, cost_pct: +cost, slippage_pct: +slip }) });
      const b = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof b.detail === "string" ? b.detail : b.detail?.[0]?.msg ?? "Comparison failed");
      setCmp(b.variants);
    } catch (e) { setErr((e as Error).message === "Failed to fetch" ? "Cannot reach the backend." : (e as Error).message); }
    setCbusy(false);
  }
  type Scn = { name: string; error?: string; cost_pct?: number; slippage_pct?: number; stocks_tested?: number; missing_symbols?: number; trades?: number;
    older?: Half; newer?: Half; buy_hold_pnl?: number; holds_up?: boolean };
  const [stress, setStress] = useState<{ scenarios: Scn[]; held: number; ran: number; note: string } | null>(null); const [sbusy, setSbusy] = useState(false);
  async function runStress() {
    setSbusy(true); setErr("");
    try {
      const r = await fetch(API + "/backtest/stress", { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({ period: "5y", cost_pct: +cost, slippage_pct: +slip }) });
      const b = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof b.detail === "string" ? b.detail : b.detail?.[0]?.msg ?? "Stress test failed");
      setStress(b);
    } catch (e) { setErr((e as Error).message === "Failed to fetch" ? "Cannot reach the backend." : (e as Error).message); }
    setSbusy(false);
  }
  async function go() {
    setBusy(true); setErr("");
    try {
      const r = await fetch(API + "/backtest", { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({ period, cost_pct: +cost, slippage_pct: +slip }) });
      const b = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof b.detail === "string" ? b.detail : b.detail?.[0]?.msg ?? "Backtest failed");
      setOut(b); setSel(b.shortlist[0] ?? b.rows.find((x: Row) => x.result)?.symbol ?? ""); setAll(false); setShowAll(false); setWhy("");
    } catch (e) { setErr((e as Error).message === "Failed to fetch" ? "Cannot reach the backend." : (e as Error).message); }
    setBusy(false);
  }
  const row = out?.rows.find(r => r.symbol === sel && r.result);
  const m = row?.result?.metrics;
  const trades = row?.result ? [...row.result.trades].reverse() : [];
  const a = out?.assumptions;

  return (
    <Panel d={1040} className="space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <div className="mr-auto"><h2 className="font-medium">Backtest</h2>
          <p className="text-xs text-slate-400">Replays your current strategy on past daily prices for your watchlist ({watch.length} symbols, up to 50 at a time; 50 stocks can take a minute). Nothing is traded.</p></div>
        <label className="text-xs text-slate-400">History
          <select className="block mt-1 p-2 rounded bg-black/40 text-slate-200 border border-white/10" value={period} onChange={e => setPeriod(e.target.value)}>
            <option value="2y">2 years</option><option value="5y">5 years</option><option value="10y">10 years</option></select></label>
        <label className="text-xs text-slate-400">Costs per side (%)<input className="block mt-1 w-24 p-2 rounded" value={cost} onChange={e => setCost(e.target.value)} /></label>
        <label className="text-xs text-slate-400">Slippage (%)<input className="block mt-1 w-24 p-2 rounded" value={slip} onChange={e => setSlip(e.target.value)} /></label>
        <button className="tn-cta px-4 py-2 disabled:opacity-50" disabled={busy || watch.length === 0} onClick={go}>{busy ? "Running…" : "Run backtest"}</button>
        <button className="px-4 py-2 rounded border border-white/20 text-slate-200 disabled:opacity-50" disabled={cbusy || busy || watch.length === 0} onClick={compare}>{cbusy ? "Comparing… (about a minute)" : "Compare rule sets"}</button>
        <button className="px-4 py-2 rounded border border-white/20 text-slate-200 disabled:opacity-50" disabled={sbusy || cbusy || busy || watch.length === 0} onClick={runStress}>{sbusy ? "Stress testing… (a few minutes)" : "Stress-test the dip strategy"}</button>
      </div>
      {watch.length === 0 && <p className="text-sm text-slate-400">Add symbols to your watchlist first.</p>}
      {err && <p className="text-rose-400 text-sm">{err}</p>}

      {cmp && (
        <div className="space-y-2">
          <h3 className="font-medium text-sm">Rule sets compared on the same stocks</h3>
          <div className="overflow-x-auto"><table className="w-full text-sm">
            <thead><tr className="text-left text-xs text-slate-400"><th className="py-1 pr-3">Rule set</th><th className="pr-3">Trades</th><th className="pr-3">Older 60%: P&amp;L</th><th className="pr-3">Newer 40%: P&amp;L</th><th className="pr-3">Profit factor (old / new)</th><th className="pr-3">Stocks passing all checks</th><th>Holds up?</th></tr></thead>
            <tbody>{cmp.map(v => { if (v.error) return <tr key={v.name} className="border-t border-white/10"><td className="py-2 pr-3">{v.name}</td><td colSpan={6} className="text-amber-300">{v.error}</td></tr>; const ok = v.older.pnl > 0 && v.newer.pnl > 0; return (
              <tr key={v.name} className="border-t border-white/10">
                <td className="py-2 pr-3">{v.name}</td><td className="pr-3">{v.trades}</td>
                <td className={`pr-3 ${tone(v.older.pnl)}`}>{inr(v.older.pnl)}</td><td className={`pr-3 ${tone(v.newer.pnl)}`}>{inr(v.newer.pnl)}</td>
                <td className="pr-3">{v.older.profit_factor ?? "–"} / {v.newer.profit_factor ?? "–"}</td>
                <td className="pr-3">{v.candidates} of {v.stocks_tested}</td>
                <td className={ok ? "text-emerald-400" : "text-slate-400"}>{ok ? "✓ both periods profit" : "No"}</td></tr>); })}</tbody>
          </table></div>
          <p className="text-xs text-slate-400">Pick by the newer 40% only if the older 60% also made money. A rule set that wins in both periods is worth a closer look; one that wins in just one is probably luck. Trying several variants and keeping the best one is itself a source of luck, so treat a ✓ as a reason to test further, not a green light. Nothing here changes your strategy settings.</p>
        </div>
      )}
      {stress && (
        <div className="space-y-2">
          <h3 className="font-medium text-sm">Stress test: the "buy the dip" rules, unchanged, in harder situations</h3>
          <p className={`text-sm ${stress.held === stress.ran && stress.ran > 0 ? "text-emerald-400" : stress.held >= Math.ceil(stress.ran / 2) ? "text-amber-300" : "text-rose-400"}`}>
            Made money in both periods in {stress.held} of {stress.ran} situations.</p>
          <div className="overflow-x-auto"><table className="w-full text-sm">
            <thead><tr className="text-left text-xs text-slate-400"><th className="py-1 pr-3">Situation</th><th className="pr-3">Stocks</th><th className="pr-3">Trades</th><th className="pr-3">Older 60%: P&amp;L</th><th className="pr-3">Newer 40%: P&amp;L</th><th className="pr-3">Profit factor (old / new)</th><th className="pr-3">Just holding</th><th>Holds up?</th></tr></thead>
            <tbody>{stress.scenarios.map(x => x.error || !x.older || !x.newer ? (
              <tr key={x.name} className="border-t border-white/10"><td className="py-2 pr-3">{x.name}</td><td colSpan={7} className="text-amber-300">{x.error}</td></tr>) : (
              <tr key={x.name} className="border-t border-white/10">
                <td className="py-2 pr-3">{x.name}<div className="text-xs text-slate-400">costs {x.cost_pct}% + slippage {x.slippage_pct}% per side</div></td>
                <td className="pr-3">{x.stocks_tested}{x.missing_symbols ? <span className="text-xs text-slate-400"> ({x.missing_symbols} missing)</span> : null}</td>
                <td className="pr-3">{x.trades}</td>
                <td className={`pr-3 ${tone(x.older.pnl)}`}>{inr(x.older.pnl)}</td><td className={`pr-3 ${tone(x.newer.pnl)}`}>{inr(x.newer.pnl)}</td>
                <td className="pr-3">{x.older.profit_factor ?? "–"} / {x.newer.profit_factor ?? "–"}</td>
                <td className="pr-3">{inr(x.buy_hold_pnl)}</td>
                <td className={x.holds_up ? "text-emerald-400" : "text-rose-400"}>{x.holds_up ? "✓ yes" : "No"}</td></tr>))}</tbody>
          </table></div>
          <p className="text-xs text-slate-400">A rule set worth trusting should make money in most of these, including the higher-cost ones. {stress.note} Nothing here changes your settings or places an order.</p>
        </div>
      )}
      {out && a && (
        <>
          <p className="text-xs text-slate-400">Strategy {out.version}. {out.source}. Each symbol is tested on its own with capital {inr(a.capital)}, risk {a.risk_pct}% per trade, max order {inr(a.max_order_value)} (your Risk settings).
            Entries fill at the next day's open. If a day touches both stop and target, the stop counts. Long only. Costs {a.cost_pct}% per side and slippage {a.slippage_pct}% are included. Prices are not adjusted for dividends.</p>
          <div className="tn-stats">
            <Cell label="Trades (all symbols)" value={String(out.combined.trades)} />
            <Cell label="Win rate" value={out.combined.win_rate == null ? "–" : out.combined.win_rate + "%"} />
            <Cell label="Total P&L" value={inr(out.combined.total_pnl)} cls={tone(out.combined.total_pnl)} />
            <Cell label="Profit factor" value={out.combined.profit_factor == null ? "–" : String(out.combined.profit_factor)} hint="Money won on winning trades divided by money lost on losing trades. Above 1 is profitable." />
            <Cell label="Just holding instead" value={inr(out.combined.buy_hold_pnl)} cls={tone(out.combined.buy_hold_pnl)} hint="Buying the same amount on day one and holding to the end, after the same costs." />
          </div>
          {out.combined.trades < 30 && <p className="text-amber-300 text-sm">Only {out.combined.trades} trades in total. That is too few to trust: a handful of lucky or unlucky trades can swing every number here. Use more symbols or a longer history.</p>}

          <div className="space-y-2">
            <h3 className="font-medium">Shortlist: passed the checklist on past prices AND signalling BUY today</h3>
            {out.shortlist.length === 0
              ? <p className="text-sm text-slate-400">None right now. That is a normal answer: it means no stock both has a track record with these rules and is signalling BUY today. Do not loosen the rules to force one.</p>
              : <div className="flex flex-wrap gap-2">{out.shortlist.map(s => { const r = out.rows.find(x => x.symbol === s)!; return (
                  <button key={s} className="px-3 py-2 rounded border border-emerald-500/60 text-left text-sm tn-badge-buy" onClick={() => setSel(s)}>
                    <b>{s}</b> <span className="text-emerald-300">BUY {r.today!.confidence}</span><br />
                    <span className="text-slate-300 text-xs tabular-nums">entry {r.today!.entry} · stop {r.today!.stop_loss} · target {r.today!.target}</span></button>); })}</div>}
            <p className="text-xs text-slate-400">The checklist is fixed and shown per stock (click Why). Even a stock that passes can lose: it only means the rules worked on that stock before. With {out.combined.symbols_tested} stocks tested, some will pass by luck alone. Use it to decide what to watch and paper-trade, not as advice.</p>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-sm tabular-nums">
              <thead className="text-slate-400 text-left"><tr>{["Stock", "Checklist", "Trades", "Win %", "Profit factor", "P&L", "Older 60%", "Newer 40%", "Today", ""].map(h => <th key={h} className="pr-4">{h}</th>)}</tr></thead>
              <tbody>{[...out.rows].sort((x, y) => (y.verdict?.passed ?? -1) - (x.verdict?.passed ?? -1) || (y.result?.metrics.total_pnl ?? -1e9) - (x.result?.metrics.total_pnl ?? -1e9))
                .filter((r, i) => showAll || i < 12 || r.symbol === sel).map(r => r.error || !r.result || !r.verdict || !r.today ? (
                <tr key={r.symbol} className="border-t border-slate-800"><td className="py-1 pr-4">{r.symbol}</td><td colSpan={9} className="text-rose-400">{r.error}</td></tr>
              ) : (
                <Fragment key={r.symbol}>
                  <tr className={`border-t border-slate-800 cursor-pointer ${r.symbol === sel ? "bg-white/5" : ""}`} onClick={() => setSel(r.symbol)}>
                    <td className="py-1 pr-4 font-medium">{r.symbol}</td>
                    <td className={`pr-4 ${r.verdict.label === "Candidate" ? "text-emerald-400" : "text-slate-300"}`}>{r.verdict.label} ({r.verdict.passed}/{r.verdict.total})</td>
                    <td className="pr-4">{r.result.metrics.trades}</td><td className="pr-4">{r.result.metrics.win_rate ?? "–"}</td><td className="pr-4">{r.result.metrics.profit_factor ?? "–"}</td>
                    <td className={`pr-4 ${tone(r.result.metrics.total_pnl)}`}>{inr(r.result.metrics.total_pnl)}</td>
                    <td className={`pr-4 ${tone(r.result.halves.first.pnl)}`}>{inr(r.result.halves.first.pnl)}</td><td className={`pr-4 ${tone(r.result.halves.second.pnl)}`}>{inr(r.result.halves.second.pnl)}</td>
                    <td className={`pr-4 ${r.today.action === "BUY" ? "text-emerald-400" : r.today.action === "SELL" ? "text-rose-400" : "text-slate-300"}`}>{r.today.action} {r.today.confidence}</td>
                    <td><button className="text-slate-400 underline" onClick={e => { e.stopPropagation(); setWhy(why === r.symbol ? "" : r.symbol); }}>{why === r.symbol ? "Hide" : "Why?"}</button></td>
                  </tr>
                  {why === r.symbol && <tr className="bg-black/30"><td colSpan={10} className="p-3"><ul className="space-y-1">{r.verdict.checks.map((c, i) => <li key={i} className={c.ok ? "text-emerald-300" : "text-slate-400"}>{c.ok ? "✓" : "✗"} {c.text}</li>)}</ul>
                    <p className="text-xs text-slate-400 pt-2">Older/newer split date: {r.result.halves.split_date}. Today's signal is from the latest daily bar ({r.today.as_of}).</p></td></tr>}
                </Fragment>))}</tbody>
            </table>
            {out.rows.length > 12 && <button className="text-sm text-slate-300 underline mt-2" onClick={() => setShowAll(!showAll)}>{showAll ? "Show fewer" : `Show all ${out.rows.length} stocks`}</button>}
          </div>

          {row?.result && m && (
            <div className="space-y-3">
              <p className="text-xs text-slate-400">{sel}: {row.result.tested_from} to {row.result.tested_to} ({row.result.bars_tested} trading days; the first 200 days are skipped so the 200-day average exists).</p>
              <div className="tn-stats">
                <Cell label="Trades" value={`${m.trades} (${m.wins} won, ${m.losses} lost)`} />
                <Cell label="Win rate" value={m.win_rate == null ? "–" : m.win_rate + "%"} />
                <Cell label="Total P&L" value={inr(m.total_pnl)} cls={tone(m.total_pnl)} hint="After costs and slippage" />
                <Cell label="Return on capital" value={`${m.return_pct}%`} cls={tone(m.return_pct)} />
                <Cell label="Max drawdown" value={`${inr(m.max_drawdown)} (${m.max_drawdown_pct}%)`} cls="text-rose-400" hint="Biggest fall from a previous high point of the account" />
                <Cell label="Profit factor" value={m.profit_factor == null ? (m.trades ? "no losses" : "–") : String(m.profit_factor)} />
                <Cell label="Average win" value={inr(m.avg_win)} cls="text-emerald-400" />
                <Cell label="Average loss" value={inr(m.avg_loss)} cls="text-rose-400" />
                <Cell label="Largest win" value={inr(m.largest_win)} />
                <Cell label="Largest loss" value={inr(m.largest_loss)} />
                <Cell label="Average per trade" value={inr(m.expectancy)} cls={tone(m.expectancy)} />
                <Cell label="Average R" value={m.avg_r == null ? "–" : String(m.avg_r)} hint="Profit measured in units of the amount risked. 1R = the risk you took on the trade." />
                <Cell label="Days held (avg)" value={m.avg_bars_held == null ? "–" : String(m.avg_bars_held)} />
                <Cell label="Time in market" value={`${m.time_in_market_pct}%`} />
                <Cell label={`Just holding ${sel}`} value={`${inr(m.buy_hold_pnl)} (${m.buy_hold_pct}% price change)`} cls={tone(m.buy_hold_pnl)} hint="Same order size bought on the first test day and held, after costs" />
                <Cell label="Signals skipped" value={`${m.skipped_gap} gap, ${m.skipped_size} too small`} hint="Gap: the next open was already past the stop or target. Too small: the risk rules allowed less than 1 share." />
              </div>
              {m.trades > 0 && m.trades < 15 && <p className="text-amber-300 text-sm">Only {m.trades} trades for {sel}: treat these numbers as a rough hint at best.</p>}
              <Curve pts={row.result.equity} base={row.result.params.capital} />

              <button className="text-sm text-slate-300 underline" onClick={() => setAll(!all)}>{all ? "Hide trades" : `Show all ${trades.length} trades`}</button>
              {all && (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm tabular-nums">
                    <thead className="text-slate-400 text-left"><tr>{["#", "Signal", "Bought", "Sold", "Entry", "Exit", "Qty", "P&L", "%", "R", "Days", "Why it ended"].map(h => <th key={h} className="pr-4">{h}</th>)}</tr></thead>
                    <tbody>{trades.map(t => (
                      <Fragment key={t.n}><tr className="border-t border-slate-800">
                        <td className="py-1 pr-4">{t.n}</td><td className="pr-4">{t.signal_date}</td><td className="pr-4">{t.entry_date}</td><td className="pr-4">{t.exit_date}</td>
                        <td className="pr-4">{t.entry}</td><td className="pr-4">{t.exit}</td><td className="pr-4">{t.qty}</td>
                        <td className={`pr-4 ${tone(t.pnl)}`}>{inr(t.pnl)}</td><td className={`pr-4 ${tone(t.pnl_pct)}`}>{t.pnl_pct}%</td><td className="pr-4">{t.r_multiple ?? "–"}</td><td className="pr-4">{t.bars}</td><td>{t.reason}</td>
                      </tr></Fragment>))}</tbody>
                  </table>
                </div>
              )}
            </div>
          )}
          <p className="text-xs text-slate-400">A backtest shows how these rules would have done on past prices, not how they will do. Tuning the settings until the past looks good usually makes the future worse, so test on symbols and periods you did not tune on.</p>
        </>
      )}
    </Panel>
  );
}
