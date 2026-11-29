import type { ReactNode } from "react";

/* Opening scene, following the storyboard: 1) a glowing stick figure walks in carrying a briefcase,
   2) he bows, puts it down and kneels to open it, 3) light and sparks pour out, 4) the login panel rises
   out of the case while he stands up and steps back. Pure SVG + CSS (see the tn-scene rules in index.css).
   Coordinates are a 760 x 540 box: ground y=500, body x=346, case centred at x=450 once set down. */

const BX = 395, BY = 428;                       // ground case top-left (110 x 72)

function CaseBody({ x, y, split }: { x: number; y: number; split?: boolean }) {
  const top = split ? y + 18 : y;
  return (
    <>
      <rect x={x} y={top} width="110" height={split ? 54 : 72} rx="7" fill="url(#tnCase)" stroke="#5fd8ff" strokeWidth="2" />
      <rect x={x + 20} y={top + (split ? 4 : 22)} width="10" height="12" rx="2" fill="#ffd98a" />
      <rect x={x + 80} y={top + (split ? 4 : 22)} width="10" height="12" rx="2" fill="#ffd98a" />
      {!split && <line x1={x + 4} y1={y + 18} x2={x + 106} y2={y + 18} stroke="#5fd8ff" strokeOpacity=".5" />}
    </>
  );
}

const SPARKS = [[-90, 0], [-60, 0.5], [-30, 1.1], [-8, 0.2], [18, 0.8], [44, 1.4], [70, 0.35], [96, 1.0], [-75, 1.7], [60, 1.9]];

export default function Scene({ children }: { children: ReactNode }) {
  const limb = { stroke: "#f2fbff", strokeWidth: 6, strokeLinecap: "round" } as const;
  return (
    <>
      <svg className="tn-scene" viewBox="0 0 760 540" width="760" height="540" aria-hidden="true">
        <defs>
          <linearGradient id="tnBeam" x1="0" y1="1" x2="0" y2="0">
            <stop offset="0" stopColor="#5fd8ff" stopOpacity=".55" /><stop offset=".55" stopColor="#8b3dff" stopOpacity=".18" /><stop offset="1" stopColor="#8b3dff" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="tnCase" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#4a2a8a" /><stop offset="1" stopColor="#0c0820" /></linearGradient>
          <linearGradient id="tnGround" x1="0" x2="1">
            <stop offset="0" stopColor="#8b3dff" stopOpacity="0" /><stop offset=".5" stopColor="#5fd8ff" stopOpacity=".9" /><stop offset="1" stopColor="#8b3dff" stopOpacity="0" />
          </linearGradient>
          <radialGradient id="tnFloor" cx=".5" cy=".5" r=".5"><stop offset="0" stopColor="#5fd8ff" stopOpacity=".22" /><stop offset="1" stopColor="#8b3dff" stopOpacity="0" /></radialGradient>
        </defs>

        <ellipse className="tn-ground" cx="380" cy="500" rx="560" ry="46" fill="url(#tnFloor)" />
        <rect className="tn-ground" x="40" y="499" width="680" height="2" fill="url(#tnGround)" />
        <polygon className="tn-beam" points="402,446 498,446 640,50 260,50" fill="url(#tnBeam)" />

        <g className="gcase">
          <ellipse cx="450" cy="502" rx="90" ry="7" fill="#5fd8ff" opacity=".25" />
          <CaseBody x={BX} y={BY} split />
          <g className="lid">
            <rect x={BX} y={BY} width="110" height="18" rx="6" fill="url(#tnCase)" stroke="#5fd8ff" strokeWidth="2" />
            <path d={`M${BX + 45} ${BY} v-6 a3 3 0 0 1 3 -3 h14 a3 3 0 0 1 3 3 v6`} fill="none" stroke="#f2fbff" strokeWidth="3" />
          </g>
          <line className="tn-slit" x1={BX + 4} y1={BY + 18} x2={BX + 106} y2={BY + 18} stroke="#d6f8ff" strokeWidth="3" />
        </g>
        <ellipse className="tn-ring r1" cx="450" cy="446" rx="90" ry="14" fill="none" stroke="#5fd8ff" strokeWidth="2" />
        <ellipse className="tn-ring r2" cx="450" cy="446" rx="90" ry="14" fill="none" stroke="#b98cff" strokeWidth="2" />

        {/* the figure is drawn after the case so his hands show over it while he kneels */}
        <g className="enter"><g className="back"><g className="drop">
          <g className="leg b"><line x1="346" y1="410" x2="346" y2="455" {...limb} /><g className="shin"><line x1="346" y1="455" x2="346" y2="500" {...limb} /></g></g>
          <g className="leg f"><line x1="346" y1="410" x2="346" y2="455" {...limb} /><g className="shin"><line x1="346" y1="455" x2="346" y2="500" {...limb} /></g></g>
          <g className="upper">
            <line x1="346" y1="308" x2="346" y2="410" {...limb} />
            <circle cx="346" cy="288" r="20" fill="#05030d" stroke="#f2fbff" strokeWidth="6" />
            <circle cx="354" cy="284" r="2.6" fill="#5fd8ff" />
            <g className="arm free"><line x1="346" y1="326" x2="326" y2="398" {...limb} /></g>
            <g className="arm hold"><line x1="346" y1="326" x2="388" y2="402" {...limb} /></g>
          </g>
          <g className="carried">
            <path d="M378 406 v-10 a4 4 0 0 1 4 -4 h12 a4 4 0 0 1 4 4 v10" fill="none" stroke="#f2fbff" strokeWidth="3" />
            <CaseBody x={333} y={406} />
          </g>
        </g></g></g>

        {SPARKS.map(([x, d], i) => <circle key={i} className="tn-spark" cx={450 + x} cy="440" r="2.4" fill={i % 2 ? "#5fd8ff" : "#b98cff"} style={{ ["--x" as string]: `${x * 0.5}px`, ["--sd" as string]: `${d}s` }} />)}
      </svg>
      <div className="tn-cardslot">{children}</div>
    </>
  );
}
