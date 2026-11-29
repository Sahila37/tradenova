import { Fragment, useEffect, useState } from "react";
import Login from "./Login";
import Backtest from "./Backtest";
import Risk from "./Risk";
import Broker from "./Broker";
import { Backdrop, Clock, CountUp, Panel, cssVars, reduced, setCalm, useParallax } from "./Cinema";
import ExitPlanner from "./ExitPlanner";

const API = "http://localhost:8000";
type Pos = { id: number; symbol: string; qty: number; entry: number; stop_loss: number; target: number; price: number | null; pnl: number | null };
type Reason = { key: string; ok: boolean; points: number; max: number; text: string };
type Row = {
  symbol: string; error: string | null; as_of?: string; price?: number; trend?: string | null; rsi?: number | null;
  macd?: number | null; macd_signal?: number | null; macd_hist?: number | null; volume?: number; avg_volume?: number | null;
  volume_spike?: boolean | null; atr?: number | null;
  action?: "BUY" | "SELL" | "HOLD"; confidence?: number; strength?: string; buy_score?: number; sell_score?: number;
  entry?: number | null; stop_loss?: number | null; target?: number | null; risk_reward?: number | null;
  reasons?: Reason[]; against?: string[]; version?: string;
  dip?: { action: "BUY" | "SELL" | "HOLD"; stop_loss: number | null; target: number | null; risk_reward: number | null; version: string } | null;
};
type SigRec = { id: number; at: string | null; symbol: string; version: string; action: string; confidence: number; entry: number | null; stop_loss: number | null; target: number | null; as_of: string | null };
type Strat = { params: Record<string, number>; version: string; defaults: Record<string, number> };
type SortKey = "symbol" | "price" | "rsi" | "volume" | "signal" | "confidence";
type Dash = {
  mode: string; master_switch: boolean; capital: number; invested: number; available: number;
  realized_pnl: number; unrealized_pnl: number | null; market_data: string; broker: string; positions: Pos[];
};

const STRAT_FIELDS: [string, string][] = [
  ["min_confidence", "Minimum confidence to act on (0-100)"], ["strong_confidence", "Strong signal from (0-100)"],
  ["buy_rsi_low", "BUY: RSI range from"], ["buy_rsi_high", "BUY: RSI range to"],
  ["sell_rsi_low", "SELL: RSI range from"], ["sell_rsi_high", "SELL: RSI range to"],
  ["vol_mult", "Volume vs average (x)"], ["atr_stop_mult", "Stop distance (x ATR)"], ["rr_target", "Target (x risk)"],
];
const WEIGHT_FIELDS: [string, string][] = [
  ["w_trend_cross", "Points: 20-day vs 50-day average"], ["w_price_sma20", "Points: price vs 20-day average"],
  ["w_long_trend", "Points: price vs 200-day average"], ["w_rsi", "Points: RSI range"], ["w_macd", "Points: MACD"], ["w_volume", "Points: volume"],
];

const inr = (n: number | null) => (n == null ? "n/a" : "₹" + Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 }));

class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.status = status; }
}

async function api(path: string, token: string, init: RequestInit = {}) {
  const r = await fetch(API + path, { ...init, headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, ...init.headers } });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(typeof body.detail === "string" ? body.detail : body.detail?.[0]?.msg ?? "Request failed", r.status);
  return body;
}

const Stat = ({ label, value, count, tone = "", d = 0 }: { label: string; value?: string; count?: number; tone?: string; d?: number }) => (
  <div className="tn-stat tn-rise" style={cssVars({ "--d": `${d}ms` })}><div className="text-xs text-slate-400">{label}</div>
    <div className={`v ${tone}`}>{count != null ? <CountUp value={count} format={inr} /> : value}</div></div>
);
const Status = ({ label, ok, text = "Connected" }: { label: string; ok: boolean; text?: string }) => (
  <span className="flex items-center gap-2 text-sm"><i className={`w-2 h-2 rounded-full ${ok ? "bg-emerald-400" : "bg-slate-500"}`} />{label}: {ok ? text : "Not Connected"}</span>
);
const trendTone = (t?: string | null) => (t === "Up" ? "text-emerald-400" : t === "Down" ? "text-rose-400" : "text-slate-300");
const num = (n: number | null | undefined, d = 2) => (n == null ? "–" : n.toLocaleString("en-IN", { maximumFractionDigits: d }));
const Badge = ({ a }: { a?: string }) => (
  <span className={`px-2 py-0.5 rounded text-xs font-semibold ${a === "BUY" ? "tn-badge-buy bg-emerald-500/20 text-emerald-300" : a === "SELL" ? "tn-badge-sell bg-rose-500/20 text-rose-300" : "bg-slate-600/30 text-slate-300"}`}>{a ?? "–"}</span>
);

export default function App() {
  const [token, setToken] = useState(sessionStorage.getItem("tn") ?? "");
  const [d, setD] = useState<Dash | null>(null); const [msg, setMsg] = useState("");
  const [f, setF] = useState({ symbol: "", entry: "", stop_loss: "", target: "" });
  const [exit, setExit] = useState<Record<number, string>>({});
  const [cfg, setCfg] = useState<Record<string, string> | null>(null); const [note, setNote] = useState("");
  const [exitInfo, setExitInfo] = useState(""); const [exitDone, setExitDone] = useState("");
  const [watch, setWatch] = useState<string[]>([]); const [newSym, setNewSym] = useState(""); const [wmsg, setWmsg] = useState("");
  const [scan, setScan] = useState<{ source: string; rows: Row[]; dip_market?: { ok: boolean | null; error: string | null } } | null>(null); const [scanning, setScanning] = useState(false);
  const [sort, setSort] = useState<{ k: SortKey; asc: boolean }>({ k: "signal", asc: false });
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [expl, setExpl] = useState<Record<string, { text: string; source: string; note: string } | "loading" | "error">>({});
  const explain = (sym: string) => {
    setExpl(e => ({ ...e, [sym]: "loading" }));
    api("/explain/signal", token, { method: "POST", body: JSON.stringify({ symbol: sym }) })
      .then(r => setExpl(e => ({ ...e, [sym]: r }))).catch(() => setExpl(e => ({ ...e, [sym]: "error" })));
  };
  const [strat, setStrat] = useState<Strat | null>(null); const [sform, setSform] = useState<Record<string, string> | null>(null); const [snote, setSnote] = useState(""); const [serr, setSerr] = useState("");
  const [sigs, setSigs] = useState<SigRec[]>([]);
  const [loadErr, setLoadErr] = useState(""); const [exitErr, setExitErr] = useState(""); const [lastCheck, setLastCheck] = useState("");
  const rootRef = useParallax();
  const [calm, setCalmState] = useState(reduced());

  const logout = () => { sessionStorage.removeItem("tn"); setToken(""); };
  const load = () => api("/dashboard", token).then(x => { setD(x); setLoadErr(""); }).catch((e: Error) => {
    if (e instanceof ApiError && e.status === 401) logout();      // expired or invalid login
    else setLoadErr(`Could not load your dashboard (${e.message}). Is the backend running?`);
  });
  const loadSigs = () => api("/signals", token).then(setSigs).catch(() => {});
  const strs = (o: Record<string, number>) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, String(v)]));
  useEffect(() => { if (token) { sessionStorage.setItem("tn", token); load(); } }, [token]);
  useEffect(() => { if (token) api("/settings", token).then(r => setCfg(Object.fromEntries(Object.entries(r).map(([k, v]) => [k, String(v)])))).catch(() => {}); }, [token]);
  useEffect(() => { if (token) api("/watchlist", token).then(r => setWatch(r.symbols)).catch(() => {}); }, [token]);
  useEffect(() => { if (token) api("/strategy", token).then((r: Strat) => { setStrat(r); setSform(strs(r.params)); }).catch(() => {}); }, [token]);
  useEffect(() => { if (token) loadSigs(); }, [token]);
  useEffect(() => {      // every minute while this page is open: close paper positions whose stop-loss or target was hit
    if (!token) return;
    let stop = false;
    const run = () => api("/paper/check-exits", token, { method: "POST" }).then((r: { closed: { symbol: string; reason: string; price: number; pnl: number }[]; skipped: { symbol: string; why: string }[] }) => {
      if (stop) return;
      setExitInfo(r.skipped.map(x => `${x.symbol}: ${x.why}`).join(" | "));
      if (r.closed.length) { setMsg(""); setExitDone(r.closed.map(c => `${c.symbol} closed at ${c.price} (${c.reason === "stop" ? "stop-loss hit" : "target hit"}), P&L ${inr(c.pnl)}`).join(". ")); load(); }
      setLastCheck(new Date().toLocaleTimeString("en-IN")); setExitErr("");
    }).catch((e: Error) => {
      if (stop) return;
      if (e instanceof ApiError && e.status === 401) logout();      // login expired: sign in again, stops cannot be checked without it
      else setExitErr(`Auto-exit check failed (${e.message}). Your stop-losses and targets are NOT being watched right now.`);
    });
    const first = setTimeout(run, 4000), id = setInterval(run, 60000);
    return () => { stop = true; clearTimeout(first); clearInterval(id); };
  }, [token]);   // eslint-disable-line react-hooks/exhaustive-deps
  const shell = (live: boolean, dim: boolean, kids: React.ReactNode) => <div ref={rootRef} className={`tn-root${calm ? " calm" : ""}`}><Backdrop key={String(calm)} live={live} dim={dim} />{kids}<button type="button" className="tn-calm" onClick={() => { setCalm(!calm); setCalmState(!calm); }}>{calm ? "Motion: calm (click for full)" : "Calm mode"}</button></div>;
  if (!token) return shell(true, false, <Login onToken={setToken} />);
  if (!d) return shell(false, true, loadErr ? (
    <div className="tn-content text-slate-200 space-y-3"><p className="text-rose-400">{loadErr}</p>
      <button className="border border-slate-600 px-3 py-1 rounded" onClick={load}>Try again</button></div>) : null);

  const act = async (p: () => Promise<unknown>) => { try { await p(); setMsg(""); load(); } catch (e) { setMsg((e as Error).message); } };
  const wl = async (p: () => Promise<{ symbols: string[] }>) => { try { setWatch((await p()).symbols); setWmsg(""); } catch (e) { setWmsg((e as Error).message); } };
  const runScan = async () => {
    setScanning(true); setWmsg("");
    try { setScan(await api("/scanner", token, { method: "POST" })); load(); loadSigs(); } catch (e) { setWmsg((e as Error).message); }
    setScanning(false);
  };
  const fillOrder = (r: Row) => {
    setF({ symbol: r.symbol, entry: String(r.entry), stop_loss: String(r.stop_loss), target: String(r.target) });
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const saveStrat = () => {
    if (!sform) return;
    if ((+sform.min_confidence < 60 || +sform.atr_stop_mult < 1) && !confirm("These settings make the strategy act on weaker signals or use very tight stops. Save anyway?")) return;
    setSerr(""); setSnote("");
    api("/strategy", token, { method: "PUT", body: JSON.stringify(Object.fromEntries(Object.entries(sform).map(([k, v]) => [k, v.trim() === "" ? NaN : +v]))) })
      .then((r: Strat) => { setStrat(r); setSform(strs(r.params)); setScan(null); setSnote(`Saved. New signals use strategy ${r.version}. Run the scan again.`); })
      .catch(e => setSerr((e as Error).message));
  };
  const keyOf = (r: Row) => {
    switch (sort.k) {
      case "price": return r.price;
      case "rsi": return r.rsi;
      case "volume": return r.volume;
      case "confidence": return r.confidence;
      case "signal": return r.action === undefined ? undefined : (r.action === "HOLD" ? 0 : 1000) + (r.confidence ?? 0);
      default: return undefined;
    }
  };
  const rows = [...(scan?.rows ?? [])].sort((a, b) => (sort.k === "symbol" ? a.symbol.localeCompare(b.symbol) : (keyOf(a) ?? -1e18) - (keyOf(b) ?? -1e18)) * (sort.asc ? 1 : -1));
  const th = (k: SortKey, label: string) => (
    <th className="cursor-pointer select-none pr-4" onClick={() => setSort(s => ({ k, asc: s.k === k ? !s.asc : k === "symbol" }))}>{label}{sort.k === k ? (sort.asc ? " ▲" : " ▼") : ""}</th>
  );
  const rr = +f.entry > +f.stop_loss && +f.stop_loss > 0 ? ((+f.target - +f.entry) / (+f.entry - +f.stop_loss)).toFixed(2) : "–";
  const input = "bg-white/10 p-2 rounded w-full";
  const total = sform ? WEIGHT_FIELDS.reduce((s, [k]) => s + (+sform[k] || 0), 0) : 100;

  return shell(false, true, (
    <div className="tn-content text-slate-200">
      <header className="flex flex-wrap items-center gap-6 tn-drop">
        <h1 className="tn-brand tn-serif mr-auto">TradeNova</h1>
        <Clock />
        <span className="px-2 py-1 rounded bg-amber-400/15 text-amber-300 text-sm">{d.mode === "paper" ? "Paper trading" : "Live"}</span>
        <span className="text-sm">Master switch: {d.master_switch ? "On" : "Off"}</span>
        <Status label="Market data" ok={d.market_data !== "Not Connected"} text={d.market_data} />
        <Status label="Groww" ok={d.broker === "Connected"} />
        <button className="tn-stop px-3 py-1 text-sm" onClick={() => act(async () => { await api("/bot/stop", token, { method: "POST" }); setNote("Emergency stop done: master switch and live mode are OFF."); })}>Emergency stop</button>
      </header>

      <section className="tn-stats">
        <Stat d={80} label="Capital" count={d.capital} />
        <Stat d={160} label="Available" count={d.available} />
        <Stat d={240} label="Invested" count={d.invested} />
        <Stat d={320} label="Realized P&L" count={d.realized_pnl} tone={d.realized_pnl >= 0 ? "text-emerald-400" : "text-rose-400"} />
        <Stat d={400} label="Unrealized P&L" {...(d.unrealized_pnl == null ? { value: "Needs market data" } : { count: d.unrealized_pnl })} />
      </section>

      <Panel d={440} className="grid md:grid-cols-3 gap-6">
        <form className="space-y-2" onSubmit={e => { e.preventDefault(); act(() => api("/paper/orders", token, { method: "POST", body: JSON.stringify({ ...f, entry: +f.entry, stop_loss: +f.stop_loss, target: +f.target }) })); }}>
          <h2 className="font-medium">New paper trade</h2>
          {(["symbol", "entry", "stop_loss", "target"] as const).map(k => (
            <input key={k} className={input} placeholder={k.replace("_", " ")} value={f[k]} onChange={e => setF({ ...f, [k]: e.target.value })} />
          ))}
          <ExitPlanner token={token} symbol={f.symbol} entry={f.entry} onApply={(stop, target) => setF(prev => ({ ...prev, stop_loss: stop, target }))} />
          <p className="text-sm text-slate-400">Risk/reward {rr}. Quantity is sized by the risk engine. Entry must be within 2% of the latest market price.</p>
          <button className="w-full tn-cta p-2 rounded font-medium">Place paper order</button>
          {msg && <p className="text-rose-400 text-sm">{msg}</p>}
        </form>

        <div className="md:col-span-2">
          <h2 className="font-medium mb-2">Open positions</h2>
          <p className="text-xs text-slate-400">Auto-exit: while this page is open, stop-loss and target are checked every minute on delayed prices. A trade closes at the price seen then, which can be past the stop.</p>
          {exitErr && <p className="text-rose-400 text-sm font-medium">{exitErr}</p>}
          {lastCheck && !exitErr && <p className="text-xs text-slate-500">Last checked {lastCheck}</p>}
          {exitDone && <p className="text-emerald-400 text-sm">{exitDone}</p>}
          {exitInfo && <p className="text-amber-300 text-sm">{exitInfo}</p>}
          {d.positions.length === 0 ? <p className="text-slate-400 text-sm">No open positions. Place a paper order to start.</p> : (
            <table className="w-full text-sm tabular-nums"><thead className="text-slate-400 text-left"><tr><th>Symbol</th><th>Qty</th><th>Entry</th><th>Stop</th><th>Target</th><th>Price</th><th>P&L</th><th></th></tr></thead>
              <tbody>{d.positions.map(p => (
                <tr key={p.id} className="border-t border-slate-800"><td className="py-2">{p.symbol}</td><td>{p.qty}</td><td>{p.entry}</td><td>{p.stop_loss}</td><td>{p.target}</td>
                  <td>{num(p.price)}</td><td className={p.pnl == null ? "" : p.pnl >= 0 ? "text-emerald-400" : "text-rose-400"}>{num(p.pnl)}</td>
                  <td className="flex gap-2 py-1"><input className="bg-white/10 p-1 rounded w-24" placeholder="Exit (blank = market)" value={exit[p.id] ?? ""} onChange={e => setExit({ ...exit, [p.id]: e.target.value })} />
                    <button className="border border-slate-600 px-2 rounded" onClick={() => act(() => api(`/paper/positions/${p.id}/close`, token, { method: "POST", body: JSON.stringify({ exit_price: (exit[p.id] ?? "").trim() ? +exit[p.id] : null }) }))}>Close</button></td></tr>))}</tbody></table>
          )}
        </div>
      </Panel>

      <Panel d={560} className="space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="font-medium mr-auto">Watchlist &amp; scanner</h2>
          <form className="flex gap-2" onSubmit={e => { e.preventDefault(); if (newSym.trim()) { wl(() => api("/watchlist", token, { method: "POST", body: JSON.stringify({ symbol: newSym }) })); setNewSym(""); } }}>
            <input className="bg-white/10 p-2 rounded w-40" placeholder="NSE symbol e.g. TCS" value={newSym} onChange={e => setNewSym(e.target.value)} />
            <button className="border border-slate-600 px-3 rounded">Add</button>
          </form>
          <button type="button" className="border border-slate-600 px-3 py-2 rounded" title="Adds the 50 NIFTY 50 stocks (NSE list, Aug 2026) to your watchlist" onClick={() => wl(() => api("/watchlist/preset", token, { method: "POST", body: JSON.stringify({ name: "nifty50" }) }))}>Add Nifty 50</button>
          <button className="tn-cta px-4 py-2 rounded font-medium disabled:opacity-50" disabled={scanning || watch.length === 0} onClick={runScan}>{scanning ? "Scanning…" : "Run scan"}</button>
        </div>
        {wmsg && <p className="text-rose-400 text-sm">{wmsg}</p>}
        <div className="flex flex-wrap gap-2">
          {watch.length === 0 && <p className="text-slate-400 text-sm">Your watchlist is empty. Add NSE symbols such as RELIANCE, TCS or INFY.</p>}
          {watch.map(s => (
            <span key={s} className="bg-white/10 rounded px-2 py-1 text-sm">{s}
              <button className="ml-2 text-slate-400" aria-label={`Remove ${s}`} onClick={() => wl(() => api(`/watchlist/${encodeURIComponent(s)}`, token, { method: "DELETE" }))}>×</button></span>
          ))}
        </div>
        {scan && (
          <>
            {scan.dip_market && <p className={`text-sm ${scan.dip_market.ok ? "text-emerald-400" : "text-amber-300"}`}>
              Dip strategy market filter: {scan.dip_market.error ? scan.dip_market.error + ". Dip signals are off." : scan.dip_market.ok ? "the Nifty 50 is above its 200-day average, so dip buys are allowed." : "the Nifty 50 is below its 200-day average, so dip buys are switched off today."}
              {" "}Dip BUYs today: {rows.filter(r => r.dip?.action === "BUY").map(r => r.symbol).join(", ") || "none"}.</p>}
            <p className="text-xs text-slate-400">Source: {scan.source}. Daily bars. Today's unfinished bar is ignored until 4 pm IST, so signals come from completed days only (the same as the backtest). A SELL signal means exit or avoid: paper trading is long-only for now. Signals are rule-based suggestions, not advice, and nothing is traded automatically.</p>
            <div className="overflow-x-auto">
              <table className="w-full text-sm tabular-nums">
                <thead className="text-slate-400 text-left"><tr>{th("symbol", "Symbol")}{th("price", "Price")}<th className="pr-4">Trend</th>{th("rsi", "RSI")}<th className="pr-4">MACD</th><th className="pr-4">Momentum</th>{th("volume", "Volume")}{th("signal", "Signal")}<th className="pr-4" title="Buy-the-dip strategy: a separate watch signal">Dip</th>{th("confidence", "Confidence")}<th className="pr-4">Entry</th><th className="pr-4">Stop</th><th className="pr-4">Target</th><th className="pr-4">R:R</th><th></th></tr></thead>
                <tbody>{rows.map(r => r.error ? (
                  <tr key={r.symbol} className="border-t border-slate-800"><td className="py-2 pr-4">{r.symbol}</td><td colSpan={13} className="text-rose-400">{r.error}</td></tr>
                ) : (
                  <Fragment key={r.symbol}>
                    <tr className="border-t border-slate-800">
                      <td className="py-2 pr-4">{r.symbol}</td><td className="pr-4">{num(r.price)}</td>
                      <td className={`pr-4 ${trendTone(r.trend)}`}>{r.trend ?? "–"}</td><td className="pr-4">{num(r.rsi, 1)}</td>
                      <td className="pr-4">{num(r.macd)}</td>
                      <td className={`pr-4 ${r.macd_hist == null ? "" : r.macd_hist >= 0 ? "text-emerald-400" : "text-rose-400"}`}>{r.macd_hist == null ? "–" : r.macd_hist >= 0 ? "Bullish" : "Bearish"}</td>
                      <td className="pr-4">{num(r.volume, 0)}</td>
                      <td className="pr-4"><Badge a={r.action} /></td>
                      <td className="pr-4">{r.dip == null ? "–" : r.dip.action === "BUY" ? <span className="px-2 py-0.5 rounded text-xs font-semibold bg-cyan-500/20 text-cyan-300">DIP BUY</span> : r.dip.action === "SELL" ? <span className="text-xs text-slate-400">exit</span> : <span className="text-slate-500">–</span>}</td>
                      <td className="pr-4">{r.confidence ?? "–"}{r.action !== "HOLD" && r.strength ? ` (${r.strength})` : ""}</td>
                      <td className="pr-4">{r.action === "SELL" ? "–" : num(r.entry)}</td><td className="pr-4">{r.action === "SELL" ? "–" : num(r.stop_loss)}</td><td className="pr-4">{r.action === "SELL" ? "–" : num(r.target)}</td><td className="pr-4">{r.action === "SELL" ? "–" : num(r.risk_reward)}</td>
                      <td className="whitespace-nowrap">
                        {r.action === "BUY" && r.entry != null && <button className="border border-emerald-600 text-emerald-300 px-2 rounded mr-2" onClick={() => fillOrder(r)}>Use</button>}
                        <button className="text-slate-400 underline" onClick={() => setOpen({ ...open, [r.symbol]: !open[r.symbol] })}>{open[r.symbol] ? "Hide why" : "Why?"}</button>
                      </td>
                    </tr>
                    {open[r.symbol] && (
                      <tr className="bg-black/30">
                        <td colSpan={14} className="p-3 space-y-2">
                          <p className="text-slate-300">Strategy {r.version}. Buy score {r.buy_score}, sell score {r.sell_score}. Latest bar {r.as_of}. ATR {num(r.atr)}. Volume spike: {r.volume_spike == null ? "–" : r.volume_spike ? "yes" : "no"}.</p>
                          <ul className="space-y-1">
                            {(r.reasons ?? []).map(x => (
                              <li key={x.key} className={x.ok ? "text-emerald-300" : "text-slate-400"}>{x.ok ? "✓" : "✗"} {x.text}{x.max ? ` (${x.ok ? x.points : 0}/${x.max})` : ""}</li>
                            ))}
                            {(r.against ?? []).map((x, i) => <li key={i} className="text-amber-300">! {x}</li>)}
                          </ul>
                          {r.action === "HOLD" && <p className="text-slate-400">No trade: neither side scored at least the minimum confidence with a clear lead.</p>}
                          {r.dip && <p className={r.dip.action === "BUY" ? "text-cyan-300" : "text-slate-400"}>
                            Dip strategy ({r.dip.version}): {r.dip.action === "BUY" ? `DIP BUY near ${num(r.price)}, stop-loss ${num(r.dip.stop_loss)}, target ${num(r.dip.target)} (reward ${r.dip.risk_reward} times the risk).` : r.dip.action === "SELL" ? "RSI is high: the bounce has run, exit if you hold it." : "no dip buy today."}
                            {" "}Treat it as a watch idea for paper trading only. Run the stress test in the Backtest section to see how it held up on past data.</p>}
                          <div>
                            <button className="border border-white/20 text-slate-200 px-3 py-1 rounded disabled:opacity-50" disabled={expl[r.symbol] === "loading"} onClick={() => explain(r.symbol)}>
                              {expl[r.symbol] === "loading" ? "Explaining…" : "Explain in words"}</button>
                            {expl[r.symbol] === "error" && <p className="text-rose-400 mt-2">Could not make an explanation right now.</p>}
                            {expl[r.symbol] && typeof expl[r.symbol] === "object" && (() => { const x = expl[r.symbol] as { text: string; source: string; note: string }; return (
                              <div className="mt-2 space-y-1">
                                <p className="text-slate-200">{x.text}</p>
                                <p className="text-xs text-slate-400">{x.source === "ai" ? "AI-written wording of the facts above. The rules decide, the AI only explains." : "Written from fixed templates, not AI."}{x.note ? " " + x.note : ""}</p>
                              </div>); })()}
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}</tbody>
              </table>
            </div>
          </>
        )}
      </Panel>

      <Risk token={token} tick={`${d.positions.length}:${d.realized_pnl}`} />
      <Broker token={token} />
      <Backtest token={token} watch={watch} />
      <p className="tn-content text-xs text-slate-500 text-center pb-8">TradeNova is for planning and paper trading only. Nothing here is financial advice, and no real orders are placed.</p>

      {sigs.length > 0 && (
        <Panel d={680} className="space-y-2">
          <h2 className="font-medium">Recent signals</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-sm tabular-nums">
              <thead className="text-slate-400 text-left"><tr><th className="pr-4">Recorded</th><th className="pr-4">Symbol</th><th className="pr-4">Signal</th><th className="pr-4">Confidence</th><th className="pr-4">Entry</th><th className="pr-4">Stop</th><th className="pr-4">Target</th><th className="pr-4">Bar</th><th>Strategy</th></tr></thead>
              <tbody>{sigs.map(s => (
                <tr key={s.id} className="border-t border-slate-800"><td className="py-1 pr-4">{s.at ? new Date(s.at).toLocaleString("en-IN") : "–"}</td><td className="pr-4">{s.symbol}</td><td className="pr-4"><Badge a={s.action} /></td>
                  <td className="pr-4">{s.confidence}</td><td className="pr-4">{s.action === "SELL" ? "–" : num(s.entry)}</td><td className="pr-4">{s.action === "SELL" ? "–" : num(s.stop_loss)}</td><td className="pr-4">{s.action === "SELL" ? "–" : num(s.target)}</td><td className="pr-4">{s.as_of ?? "–"}</td><td>{s.version}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </Panel>
      )}

      {strat && sform && (
        <Panel d={800} className="max-w-xl space-y-2">
          <h2 className="font-medium">Strategy settings <span className="text-slate-400 text-sm font-normal">(current: {strat.version})</span></h2>
          {STRAT_FIELDS.map(([k, label]) => (
            <label key={k} className="flex items-center gap-3 text-sm"><span className="w-64 text-slate-400">{label}</span>
              <input className="bg-white/10 p-2 rounded w-28 tabular-nums" value={sform[k] ?? ""} onChange={e => setSform({ ...sform, [k]: e.target.value })} /></label>
          ))}
          <p className="text-sm text-slate-400 pt-2">Score points (must add up to 100)</p>
          {WEIGHT_FIELDS.map(([k, label]) => (
            <label key={k} className="flex items-center gap-3 text-sm"><span className="w-64 text-slate-400">{label}</span>
              <input className="bg-white/10 p-2 rounded w-28 tabular-nums" value={sform[k] ?? ""} onChange={e => setSform({ ...sform, [k]: e.target.value })} /></label>
          ))}
          <p className={`text-sm ${Math.abs(total - 100) < 1e-6 ? "text-slate-400" : "text-amber-300"}`}>Total points: {total}</p>
          <div className="flex gap-2 items-center">
            <button className="tn-cta px-4 py-2 rounded font-medium" onClick={saveStrat}>Save strategy</button>
            <button className="border border-slate-600 px-4 py-2 rounded" onClick={() => { setSform(strs(strat.defaults)); setSnote("Defaults loaded. Click Save strategy to use them."); setSerr(""); }}>Reset to defaults</button>
          </div>
          {serr && <p className="text-rose-400 text-sm">{serr}</p>}
          {snote && <p className="text-emerald-400 text-sm">{snote}</p>}
        </Panel>
      )}

      {cfg && (
        <Panel d={920} className="max-w-xl space-y-2">
          <h2 className="font-medium">Risk settings</h2>
          {([["capital", "Capital (₹)"], ["risk_per_trade_pct", "Risk per trade (%)"], ["max_positions", "Max open positions"], ["max_trades_per_day", "Max trades per day"], ["max_daily_loss", "Max daily loss (₹)"], ["max_order_value", "Max order value (₹)"]] as const).map(([k, label]) => (
            <label key={k} className="flex items-center gap-3 text-sm"><span className="w-48 text-slate-400">{label}</span>
              <input className="bg-white/10 p-2 rounded w-40 tabular-nums" value={cfg[k]} onChange={e => setCfg({ ...cfg, [k]: e.target.value })} /></label>
          ))}
          {+cfg.risk_per_trade_pct > 2 && <p className="text-amber-300 text-sm">Warning: risking more than 2% per trade is high.</p>}
          <button className="tn-cta px-4 py-2 rounded font-medium" onClick={() => {
            if ((+cfg.risk_per_trade_pct > 2 || +cfg.max_daily_loss > +cfg.capital * 0.05) && !confirm("These are high-risk settings. Save anyway?")) return;
            act(async () => { await api("/settings", token, { method: "PUT", body: JSON.stringify(Object.fromEntries(Object.entries(cfg).map(([k, v]) => [k, +v]))) }); setNote("Settings saved."); });
          }}>Save settings</button>
          {note && <p className="text-emerald-400 text-sm">{note}</p>}
        </Panel>
      )}
    </div>
  ));
}
