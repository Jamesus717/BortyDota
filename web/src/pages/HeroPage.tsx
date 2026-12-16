import { useMemo, useState } from "react";
import type { ItemStat, Site, Verdict } from "../data";
import { fmt, signed, verdict, verdictLabel } from "../data";
import { DeltaRow, RowHead } from "../components/DeltaRow";
import { LazyStage as ItemStage } from "../three/LazyStage";

const TINT: Record<Verdict, string> = { helps: "#179DAC", hurts: "#E2552A", unsure: "#8A93C8", thin: "#8A93C8" };
const PHASES = [["0-10m", "0 to 10 min"], ["10-20m", "10 to 20 min"], ["20-30m", "20 to 30 min"], ["30m+", "30 min +"]] as const;
const STATES = [["losing", "When behind"], ["even", "When even"], ["favored", "When ahead"]] as const;

function Timing({ site, heroId, s }: { site: Site; heroId: string; s: ItemStat }) {
  const t = site.timing[`${heroId}:${s.key}`] ?? {};
  const cell = (key: string, label: string) => {
    const c = t[key];
    if (!c) return <div className="cell" key={key}><b className="num">–</b><span>{label}, too few</span></div>;
    const v = verdict({ ...s, dw: c.dw, lo: c.lo, hi: c.hi, n: c.n }, site.totals.min_support);
    return (
      <div className={`cell ${v}`} key={key}>
        <b className="num">{signed(c.dw)}</b>
        <span className="num">{label}, {fmt(c.n)} buys</span>
      </div>
    );
  };
  const any = Object.keys(t).length > 0;
  return (
    <div style={{ marginTop: 28 }}>
      <h3>When it's bought</h3>
      {any ? (
        <>
          <div className="timing">{PHASES.map(([k, l]) => cell(k, l))}</div>
          <div className="timing" style={{ gridTemplateColumns: "repeat(3, 1fr)" }}>{STATES.map(([k, l]) => cell(k, l))}</div>
        </>
      ) : (
        <p className="note">Not enough games yet to split this item by timing.</p>
      )}
    </div>
  );
}

export function HeroPage({ site, slug }: { site: Site; slug: string }) {
  const hero = site.heroes.find((h) => h.slug === slug);
  const rows = useMemo(() => {
    if (!hero) return [];
    const all = site.by_hero[hero.id] ?? [];
    const rank = (s: ItemStat) => (verdict(s, site.totals.min_support) === "thin" ? 1 : 0);
    return [...all].sort((a, b) => rank(a) - rank(b) || b.dw - a.dw);
  }, [site, hero]);
  const popular = useMemo(() => [...rows].sort((a, b) => b.n - a.n)[0], [rows]);
  const [picked, setPicked] = useState<string | null>(null);

  if (!hero) {
    return (
      <section><div className="wrap empty">
        <h1 style={{ fontSize: "var(--t-2xl)" }}>We don't have that hero</h1>
        <p>Pick one from the <a href="#/heroes" style={{ color: "var(--gold)" }}>hero list</a>.</p>
      </div></section>
    );
  }

  const sel = rows.find((r) => r.key === (picked ?? popular?.key)) ?? rows[0];
  const total = rows.reduce((t, r) => t + r.n, 0);
  const best = rows.find((r) => verdict(r, site.totals.min_support) === "helps");
  const selV = sel ? verdict(sel, site.totals.min_support) : "thin";
  const scale = Math.max(10, ...rows.map((r) => Math.max(Math.abs(r.lo ?? 0), Math.abs(r.hi ?? 0)))) ;

  return (
    <>
      <div className="wrap">
        <div className="hp-head">
          <div className="hp-title">
            <a className="back" href="#/heroes">All heroes</a>
            <img className="portrait" src={hero.img} alt="" width={256} height={144} />
            <h1>{hero.name}</h1>
            {popular && (
              <p className="answer num">
                Most players open with <strong>{site.items[popular.key]?.name}</strong> ({fmt(popular.n)} of {fmt(total)} games).
                {" "}It changes win chance by <strong>{signed(popular.dw)}</strong>, {verdictLabel[verdict(popular, site.totals.min_support)].toLowerCase()}.
                {best && best.key !== popular.key && <> The clearest gain is <strong>{site.items[best.key]?.name}</strong> at <strong>{signed(best.dw)}</strong>.</>}
              </p>
            )}
          </div>
          {sel && (
            <div className="stage-frame">
              <ItemStage
                key={sel.key}
                itemKey={sel.key}
                tint={TINT[selV]}
                icon={site.items[sel.key]?.img}
                label={`3D view of ${site.items[sel.key]?.name}`}
                fallback={<div className="stage-fallback"><img src={site.items[sel.key]?.img} alt={site.items[sel.key]?.name} /></div>}
              />
              <div className="readout" aria-live="polite">
                <span className="big num">{signed(sel.dw)}</span>
                <span className="name">{site.items[sel.key]?.name} <span className={`verdict ${selV}`} style={{ marginLeft: 8 }}>{verdictLabel[selV]}</span></span>
                <span className="meta num">
                  {sel.lo != null ? `Likely between ${signed(sel.lo)} and ${signed(sel.hi!)}. ` : ""}{fmt(sel.n)} buys on {hero.name}.
                </span>
              </div>
            </div>
          )}
        </div>
      </div>

      <section style={{ paddingTop: 40 }}>
        <div className="wrap">
          <div className="section-head">
            <h2>First core items on {hero.name}</h2>
            <p>Pick an item to see it on the stand and how its effect changes with timing.</p>
          </div>
          {rows.length === 0 ? (
            <p className="empty">No first core items with enough games for {hero.name} yet.</p>
          ) : (
            <>
              <div className="rows">
                <RowHead />
                {rows.map((s) => (
                  <DeltaRow key={s.key} s={s} site={site} scale={scale} selected={s.key === sel?.key} onSelect={() => setPicked(s.key)} />
                ))}
              </div>
              {sel && <Timing site={site} heroId={hero.id} s={sel} />}
              <p className="note" style={{ marginTop: 28 }}>
                Items with fewer than {site.totals.min_support} buys on this hero are marked “Too few games”. Treat them as early signs.
                {" "}The line on each bar is the range the true value very likely sits in (95%).
              </p>
            </>
          )}
        </div>
      </section>
    </>
  );
}
