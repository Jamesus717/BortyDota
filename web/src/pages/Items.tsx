import { useMemo, useState } from "react";
import type { Site } from "../data";
import { verdict } from "../data";
import { DeltaRow, RowHead } from "../components/DeltaRow";

type Sort = "dw" | "wr" | "n";

export function Items({ site }: { site: Site }) {
  const [clearOnly, setClearOnly] = useState(false);
  const [sort, setSort] = useState<Sort>("dw");
  const rows = useMemo(() => {
    const min = site.totals.min_support;
    return site.overall
      .filter((s) => (clearOnly ? ["helps", "hurts"].includes(verdict(s, min)) : true))
      .sort((a, b) => {
        const thin = Number(verdict(a, min) === "thin") - Number(verdict(b, min) === "thin");
        return thin || b[sort] - a[sort];
      });
  }, [site, clearOnly, sort]);

  return (
    <section>
      <div className="wrap">
        <div className="section-head">
          <h1 style={{ fontSize: "var(--t-3xl)", fontWeight: 700 }}>Every first core item</h1>
          <p>All heroes together. Sort by win rate to see how differently the two lists rank the same items.</p>
        </div>
        <div className="hero-tools">
          <div className="seg" role="group" aria-label="Sort items">
            <button type="button" aria-pressed={sort === "dw"} onClick={() => setSort("dw")}>Win chance added</button>
            <button type="button" aria-pressed={sort === "wr"} onClick={() => setSort("wr")}>Win rate</button>
            <button type="button" aria-pressed={sort === "n"} onClick={() => setSort("n")}>Most bought</button>
          </div>
          <div className="seg" role="group" aria-label="Filter items">
            <button type="button" aria-pressed={!clearOnly} onClick={() => setClearOnly(false)}>All items</button>
            <button type="button" aria-pressed={clearOnly} onClick={() => setClearOnly(true)}>Clear effect only</button>
          </div>
        </div>
        <div className="rows" role="list">
          <RowHead />
          {rows.map((s) => <DeltaRow key={s.key} s={s} site={site} scale={12} />)}
        </div>
      </div>
    </section>
  );
}
