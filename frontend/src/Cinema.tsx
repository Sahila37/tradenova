import { useEffect, useRef, useState, type CSSProperties, type ReactNode, type PointerEvent as ReactPointerEvent } from "react";

/** True when the person has switched "Calm mode" on (stored in the browser). Every animation here checks it.
    Deliberately NOT tied to the Windows "show animations" setting, which many laptops have switched off. */
export const reduced = () => { try { return localStorage.getItem("tn-calm") === "1"; } catch { return false; } };
export const setCalm = (on: boolean) => { try { localStorage.setItem("tn-calm", on ? "1" : "0"); } catch { /* storage blocked: ignore */ } };

/** Inline custom property helper, e.g. cssVars({ "--d": "300ms" }). */
export const cssVars = (v: Record<string, string | number>) => v as unknown as CSSProperties;

/** A blurred night-city skyline for the login scene. Pure decoration: fixed pattern, no data. */
function City() {
  const blocks: { x: number; w: number; h: number; lit: { x: number; y: number; c: string }[] }[] = [];
  let seed = 7; const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  for (let x = -10; x < 1600; ) {
    const w = 34 + rnd() * 70, h = 60 + rnd() * 230, lit: { x: number; y: number; c: string }[] = [];
    for (let cx = x + 6; cx < x + w - 8; cx += 12) for (let cy = 400 - h + 10; cy < 392; cy += 16) if (rnd() < 0.16) lit.push({ x: cx, y: cy, c: rnd() < 0.18 ? "w" : rnd() < 0.5 ? "p" : "" });
    blocks.push({ x, w, h, lit }); x += w + rnd() * 10;
  }
  return (
    <svg className="tn-city" viewBox="0 0 1600 400" preserveAspectRatio="xMidYMax slice">
      {blocks.map((b, i) => <g key={i}><rect className="bld" x={b.x} y={400 - b.h} width={b.w} height={b.h} />{b.lit.map((l, j) => <rect key={j} className={`lit ${l.c}`} x={l.x} y={l.y} width="4" height="6" />)}</g>)}
    </svg>
  );
}

/** The whole fixed backdrop: black, with slow purple and peacock-blue light drifting behind. `dim` calms it behind the dashboard. */
export function Backdrop({ live, dim }: { live: boolean; dim: boolean }) {
  return (
    <div className={`tn-fx${dim ? " dim" : ""}${live ? " live" : ""}`} aria-hidden="true">
      <div className="tn-sky" />
      <City />
      <div className="tn-blob a" />
      <div className="tn-blob b" />
      <div className="tn-vignette" />
      <div className="tn-grain" />
    </div>
  );
}

/** Sets --px / --py (-1 to 1) on the root element as the pointer moves; the skyline and login block lean with it. */
export function useParallax() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || reduced()) return;
    let raf = 0, x = 0, y = 0;
    const apply = () => { raf = 0; el.style.setProperty("--px", x.toFixed(3)); el.style.setProperty("--py", y.toFixed(3)); };
    const move = (e: PointerEvent) => {
      x = (e.clientX / window.innerWidth - 0.5) * 2; y = (e.clientY / window.innerHeight - 0.5) * 2;
      if (!raf) raf = requestAnimationFrame(apply);
    };
    window.addEventListener("pointermove", move, { passive: true });
    return () => { window.removeEventListener("pointermove", move); if (raf) cancelAnimationFrame(raf); };
  }, []);
  return ref;
}

/** A number that eases up to its value (and between values when it changes). */
export function CountUp({ value, format }: { value: number; format: (n: number) => string }) {
  const [shown, setShown] = useState(reduced() ? value : 0);
  const from = useRef(reduced() ? value : 0);
  useEffect(() => {
    if (reduced()) { setShown(value); from.current = value; return; }
    const start = performance.now(), a = from.current, dur = 1000;
    let raf = 0;
    const tick = (now: number) => {
      const p = Math.min(1, (now - start) / dur), e = 1 - Math.pow(1 - p, 3);
      const v = a + (value - a) * e;
      from.current = v;
      setShown(p < 1 ? Math.round(v) : value);
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value]);
  return <>{format(shown)}</>;
}

/** Indian Standard Time, ticking each second. Kept in its own component so only this text re-renders. */
export function Clock() {
  const [t, setT] = useState(() => new Date());
  useEffect(() => { const id = setInterval(() => setT(new Date()), 1000); return () => clearInterval(id); }, []);
  return <span className="tn-clock">IST {t.toLocaleTimeString("en-GB", { timeZone: "Asia/Kolkata", hour12: false })}</span>;
}

/** A glass panel that rises in and carries a soft light that follows the pointer. */
export function Panel({ d = 0, className = "", children }: { d?: number; className?: string; children: ReactNode }) {
  const glow = (e: ReactPointerEvent<HTMLElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty("--mx", `${e.clientX - r.left}px`);
    e.currentTarget.style.setProperty("--my", `${e.clientY - r.top}px`);
  };
  return <section className={`tn-panel tn-rise ${className}`} style={cssVars({ "--d": `${d}ms` })} onPointerMove={glow}>{children}</section>;
}
