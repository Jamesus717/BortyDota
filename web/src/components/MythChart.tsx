import { useMemo, useRef, useState } from "react";
import type { ItemStat, Site } from "../data";
import { fmt, signed, verdict, verdictLabel } from "../data";

const W = 760, H = 460, M = { l: 56, r: 24, t: 24, b: 52 };
const FILL = { helps: "var(--arcane)", hurts: "var(--ember)", unsure: "var(--fog)", thin: "var(--fog)" } as const;
const CALLOUTS = new Set(["solar_crest", "hand_of_midas", "travel_boots", "radiance", "specialists_array", "bfury", "blink", "lotus_orb"]);

export function MythChart({ site }: { site: Site }) {
  const items = useMemo(() => site.overall.filter((s) => s.n >= site.totals.min_support), [site]);
  const [hover, setHover] = useState<ItemStat | null>(null);
  const box = useRef<HTMLDivElement>(null);

  const xs = items.map((s) => s.wr), ys = items.map((s) => s.dw);
  const x0 = Math.floor(Math.min(...xs) - 1), x1 = Math.ceil(Math.max(...xs) + 1);
  const y0 = Math.floor(Math.min(...ys) - 1), y1 = Math.ceil(Math.max(...ys) + 1);
  const sx = (v: number) => M.l + ((v - x0) / (x1 - x0)) * (W - M.l - M.r);
  const sy = (v: number) => M.t + ((y1 - v) / (y1 - y0)) * (H - M.t - M.b);
  const r = (n: number) => Math.max(5, Math.min(22, Math.sqrt(n) / 4.2));
  // Even-numbered ticks only, whatever the data range starts on.
  const evens = (a: number, b: number) => {
    const out: number[] = [];
    for (let v = Math.ceil(a / 2) * 2; v <= b; v += 2) out.push(v);
    return out;
  };
  const xt = evens(x0, x1);
  const yt = evens(y0, y1);

  const tipPos = hover && box.current
    ? { left: `${(sx(hover.wr) / W) * 100}%`, top: `${(sy(hover.dw) / H) * 100}%` }
    : undefined;

  return (
    <figure className="chart" ref={box} style={{ margin: 0 }}>
      <svg viewBox={`0 0 ${W} ${H}`} role="group" aria-label="Each item's raw win rate plotted against the win chance it actually adds">
        <g className="grid">
          {xt.map((v) => <line key={`x${v}`} x1={sx(v)} x2={sx(v)} y1={M.t} y2={H - M.b} />)}
          {yt.map((v) => <line key={`y${v}`} x1={M.l} x2={W - M.r} y1={sy(v)} y2={sy(v)} />)}
        </g>
        <line className="zero" x1={M.l} x2={W - M.r} y1={sy(0)} y2={sy(0)} />
        <line className="zero" x1={sx(50)} x2={sx(50)} y1={M.t} y2={H - M.b} strokeDasharray="3 4" />
        {xt.map((v) => <text key={`xt${v}`} className="tick" x={sx(v)} y={H - M.b + 20} textAnchor="middle">{v}%</text>)}
        {yt.map((v) => <text key={`yt${v}`} className="tick" x={M.l - 10} y={sy(v) + 4} textAnchor="end">{signed(v, 0)}</text>)}
        <text className="axis-label" x={(W + M.l) / 2} y={H - 8} textAnchor="middle">Raw win rate, what other sites show</text>
        <text className="axis-label" transform={`translate(16 ${(H - M.b + M.t) / 2}) rotate(-90)`} textAnchor="middle">Win chance it adds (ΔW)</text>
        <text className="quad" x={W - M.r - 6} y={sy(y0) - 8} textAnchor="end">High win rate, adds nothing: bought when already winning</text>
        <text className="quad" x={M.l + 8} y={M.t + 14}>Low win rate, still helps: underrated</text>

        {[...items].sort((a, b) => b.n - a.n).map((s) => {
          const v = verdict(s, site.totals.min_support);
          return (
            <circle
              key={s.key}
              className="dot"
              cx={sx(s.wr)} cy={sy(s.dw)} r={r(s.n)}
              fill={FILL[v]} fillOpacity={v === "unsure" ? 0.55 : 0.9}
              stroke="var(--abyss)" strokeWidth={2}
              tabIndex={0}
              aria-label={`${site.items[s.key]?.name}: win rate ${s.wr.toFixed(1)}%, adds ${signed(s.dw)}, ${verdictLabel[v].toLowerCase()}`}
              onMouseEnter={() => setHover(s)} onMouseLeave={() => setHover(null)}
              onFocus={() => setHover(s)} onBlur={() => setHover(null)}
              style={{ opacity: hover && hover.key !== s.key ? 0.35 : 1 }}
            />
          );
        })}
        {items.filter((s) => CALLOUTS.has(s.key)).map((s) => (
          <text key={`c${s.key}`} className="callout" x={sx(s.wr) + r(s.n) + 6} y={sy(s.dw) + 4}>{site.items[s.key]?.name}</text>
        ))}
      </svg>
      {hover && tipPos && (
        <div className="tip" style={{ ...tipPos, transform: `translate(${sx(hover.wr) > W * 0.65 ? "calc(-100% - 16px)" : "16px"}, -50%)` }}>
          <div className="t-head"><img src={site.items[hover.key]?.img} alt="" />{site.items[hover.key]?.name}</div>
          <dl className="num">
            <dt>Win rate</dt><dd>{hover.wr.toFixed(1)}%</dd>
            <dt>Win chance when bought</dt><dd>{hover.w0.toFixed(1)}%</dd>
            <dt>Win chance it adds</dt><dd>{signed(hover.dw)}</dd>
            <dt>Likely range</dt><dd>{hover.lo != null ? `${signed(hover.lo)} to ${signed(hover.hi!)}` : "–"}</dd>
            <dt>Buys</dt><dd>{fmt(hover.n)}</dd>
          </dl>
        </div>
      )}
    </figure>
  );
}
