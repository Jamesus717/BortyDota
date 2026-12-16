import { useMemo, useState } from "react";
import type { Hero, Site } from "../data";
import { fmt } from "../data";
import { HeroSearch } from "../components/HeroSearch";

export function HeroGrid({ heroes, max }: { heroes: Hero[]; max: number }) {
  return (
    <div className="heroes">
      {heroes.map((h) => (
        <a key={h.id} className="hero-tile" href={`#/hero/${h.slug}`}>
          <img src={h.img} alt="" loading="lazy" width={256} height={144} />
          <span className="data-meter" aria-hidden="true"><i style={{ width: `${(h.buys / max) * 100}%` }} /></span>
          <span className="cap"><b>{h.name}</b><span className="num">{fmt(h.buys)}</span></span>
        </a>
      ))}
    </div>
  );
}

export function Heroes({ site }: { site: Site }) {
  const [order, setOrder] = useState<"data" | "az">("data");
  const sorted = useMemo(
    () => [...site.heroes].sort((a, b) => (order === "data" ? b.buys - a.buys : a.name.localeCompare(b.name))),
    [site, order],
  );
  const max = sorted.reduce((m, h) => Math.max(m, h.buys), 0);
  return (
    <section>
      <div className="wrap">
        <div className="section-head">
          <h1 style={{ fontSize: "var(--t-3xl)", fontWeight: 700 }}>Heroes</h1>
          <p>The number on each hero is how many first core items we've scored for them. The gold bar shows it at a glance.</p>
        </div>
        <div className="hero-tools">
          <HeroSearch heroes={site.heroes} />
          <div className="seg" role="group" aria-label="Sort heroes">
            <button type="button" aria-pressed={order === "data"} onClick={() => setOrder("data")}>Most games</button>
            <button type="button" aria-pressed={order === "az"} onClick={() => setOrder("az")}>A to Z</button>
          </div>
        </div>
        <HeroGrid heroes={sorted} max={max} />
      </div>
    </section>
  );
}
