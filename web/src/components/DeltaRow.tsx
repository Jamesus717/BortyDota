import type { ItemStat, Site } from "../data";
import { fmt, signed, verdict, verdictLabel } from "../data";

/** Diverging bar around zero with the 95% range drawn as a whisker. */
export function DeltaBar({ s, scale, cls }: { s: ItemStat; scale: number; cls: string }) {
  const x = (v: number) => `${50 + (Math.max(-scale, Math.min(scale, v)) / scale) * 50}%`;
  const left = Math.min(s.dw, 0);
  const right = Math.max(s.dw, 0);
  const w = `${(Math.abs(right - left) / scale) * 50}%`;
  return (
    <div className="dbar" aria-hidden="true">
      <span className="axis" style={{ left: "50%" }} />
      <span className={`fill ${cls}`} style={{ left: x(left), width: w }} />
      {s.lo != null && s.hi != null && (
        <span className="ci" style={{ left: x(s.lo), width: `calc(${x(s.hi)} - ${x(s.lo)})` }} />
      )}
    </div>
  );
}

export function RowHead() {
  return (
    <div className="row head" aria-hidden="true">
      <span /><span>Item</span><span>Change in win chance (line = likely range)</span>
      <span style={{ textAlign: "right" }}>ΔW</span><span>Win rate, bought at</span><span style={{ textAlign: "right" }}>Buys</span>
    </div>
  );
}

type Props = {
  s: ItemStat;
  site: Site;
  scale: number;
  selected?: boolean;
  onSelect?: () => void;
};

export function DeltaRow({ s, site, scale, selected, onSelect }: Props) {
  const item = site.items[s.key];
  const v = verdict(s, site.totals.min_support);
  const range = s.lo != null && s.hi != null ? `likely between ${signed(s.lo)} and ${signed(s.hi)}` : "";
  const label = `${item?.name}: ${signed(s.dw)} win chance, ${verdictLabel[v].toLowerCase()}, ${range}. `
    + `Win rate ${s.wr.toFixed(1)}%, bought at ${s.w0.toFixed(0)}% win chance, ${fmt(s.n)} buys.`;
  const body = (
    <>
      <img className="icon" src={item?.img} alt="" loading="lazy" width={52} height={38} />
      <span className="what">
        <b>{item?.name ?? s.key}</b>
        <span className={`verdict ${v}`}>{verdictLabel[v]}</span>
      </span>
      <DeltaBar s={s} scale={scale} cls={v} />
      <span className="dwnum num">{signed(s.dw)}</span>
      <span className="wr num">{s.wr.toFixed(1)}% <span>at {s.w0.toFixed(0)}%</span></span>
      <span className="buys num">{fmt(s.n)}</span>
    </>
  );
  return onSelect ? (
    <button type="button" className="row" aria-pressed={selected} aria-label={label} onClick={onSelect}>{body}</button>
  ) : (
    <div className="row" role="listitem" aria-label={label}>{body}</div>
  );
}
