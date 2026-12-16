import { useState } from "react";
import type { Site } from "../data";
import { fmt, signed, verdict, verdictLabel } from "../data";
import { HeroSearch } from "../components/HeroSearch";
import { MythChart } from "../components/MythChart";
import { HeroGrid } from "./Heroes";
import { LazyStage as ItemStage } from "../three/LazyStage";

const SHOWCASE = ["blink", "bfury", "black_king_bar"] as const;

const MYTHS: { key: string; text: (wr: string, w0: string, dw: string) => string }[] = [
  { key: "solar_crest", text: (wr, w0, dw) => `${wr} win rate looks great, but it's bought at ${w0} win chance. What it adds: ${dw}, and we can't call it yet.` },
  { key: "hand_of_midas", text: (wr, w0, dw) => `${wr} win rate looks awful. It's bought by teams already behind (${w0}). What it adds: ${dw}, about nothing either way.` },
  { key: "travel_boots", text: (_wr, w0, dw) => `Bought when slightly ahead (${w0}), yet it costs you: ${dw}. One of the clearest drops in the game.` },
  { key: "radiance", text: (wr, _w0, dw) => `${wr} win rate and the biggest clear gain of any first item: ${dw}. Sometimes win rate is right.` },
];

export function Home({ site }: { site: Site }) {
  const [pick, setPick] = useState<(typeof SHOWCASE)[number]>("blink");
  const stat = site.overall.find((s) => s.key === pick)!;
  const v = verdict(stat, site.totals.min_support);
  const item = site.items[pick];
  const byKey = Object.fromEntries(site.overall.map((s) => [s.key, s]));

  return (
    <>
      <section className="hero">
        <div className="wrap">
          <div className="hero-copy">
            <h1 className="headline"><span className="strike">Win rate</span><br />lies.</h1>
            <p className="lede">See how much each item really changes your chance to win, from the moment you buy it.</p>
            <HeroSearch heroes={site.heroes} />
            <p className="scope num">
              Built from <b>{fmt(site.totals.matches)}</b> ranked games at <b>{site.scope.rank}</b> on patch <b>{site.scope.patch}</b>,
              {" "}<b>{fmt(site.totals.buys)}</b> first core items.
            </p>
          </div>

          <div className="stage-frame">
            <ItemStage
              itemKey={pick}
              label={`Rotating 3D ${item.name}`}
              fallback={<div className="stage-fallback"><img src={item.img} alt={item.name} /></div>}
            />
            <div className="stage-picker" role="group" aria-label="Choose an item to inspect">
              {SHOWCASE.map((k) => (
                <button key={k} type="button" aria-pressed={pick === k} onClick={() => setPick(k)}>
                  <img src={site.items[k].img} alt="" width={26} height={19} />{site.items[k].name}
                </button>
              ))}
            </div>
            <div className="readout" aria-live="polite">
              <span className="big num">{signed(stat.dw)}</span>
              <span className="name">{item.name} <span className={`verdict ${v}`} style={{ marginLeft: 8 }}>{verdictLabel[v]}</span></span>
              <span className="meta num">
                win chance as a first core item. Win rate {stat.wr.toFixed(1)}%, from {fmt(stat.n)} buys.
              </span>
            </div>
          </div>
        </div>
      </section>

      <section style={{ borderTop: "1px solid var(--line)" }}>
        <div className="wrap">
          <div className="section-head">
            <h2>What other sites show vs what an item adds</h2>
            <p>
              Good items get bought by teams that are already winning, so their win rate flatters them.
              We measure each player's win chance when they buy the item and again when they upgrade it, sell it, or the game ends.
              The difference is what the item added.
            </p>
          </div>
          <div className="myth-grid">
            <MythChart site={site} />
            <ul className="myths">
              {MYTHS.filter((m) => byKey[m.key]).map((m) => {
                const s = byKey[m.key];
                return (
                  <li key={m.key}>
                    <img src={site.items[m.key].img} alt="" width={44} height={32} />
                    <div>
                      <b>{site.items[m.key].name}</b>
                      <p className="num">{m.text(`${s.wr.toFixed(0)}%`, `${s.w0.toFixed(0)}%`, `${signed(s.dw)}`)}</p>
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        </div>
      </section>

      <section style={{ borderTop: "1px solid var(--line)" }}>
        <div className="wrap">
          <div className="section-head">
            <h2>Pick your hero</h2>
            <p>Heroes with the most games come first. More games means a sharper answer.</p>
          </div>
          <HeroGrid heroes={[...site.heroes].sort((a, b) => b.buys - a.buys).slice(0, 18)} max={site.heroes.reduce((m, h) => Math.max(m, h.buys), 0)} />
          <p style={{ marginTop: 24 }}><a href="#/heroes" style={{ color: "var(--gold)" }}>See all {site.heroes.length} heroes</a></p>
        </div>
      </section>
    </>
  );
}
