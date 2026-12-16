import type { Site } from "../data";
import { fmt } from "../data";

const W = 420, H = 300, M = { l: 44, r: 12, t: 12, b: 40 };

function Calibration({ site }: { site: Site }) {
  const s = (v: number, span: number, off: number) => off + (v / 100) * span;
  const sx = (v: number) => s(v, W - M.l - M.r, M.l);
  const sy = (v: number) => H - M.b - (v / 100) * (H - M.t - M.b);
  const pts = site.model.calibration;
  return (
    <figure className="chart" style={{ margin: 0 }}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Predicted win chance against how often those teams actually won">
        <g className="grid">{[0, 25, 50, 75, 100].map((v) => <line key={v} x1={M.l} x2={W - M.r} y1={sy(v)} y2={sy(v)} />)}</g>
        <line x1={sx(0)} y1={sy(0)} x2={sx(100)} y2={sy(100)} stroke="var(--dusk)" strokeDasharray="4 4" />
        <polyline fill="none" stroke="var(--gold)" strokeWidth={2.5} points={pts.map((p) => `${sx(p.p)},${sy(p.won)}`).join(" ")} />
        {pts.map((p) => <circle key={p.p} cx={sx(p.p)} cy={sy(p.won)} r={Math.max(4, Math.min(10, Math.sqrt(p.n) / 9))} fill="var(--gold)" stroke="var(--abyss)" strokeWidth={2}><title>{`Said ${p.p.toFixed(0)}%, won ${p.won.toFixed(0)}% (${fmt(p.n)} buys)`}</title></circle>)}
        {[0, 50, 100].map((v) => <text key={v} className="tick" x={sx(v)} y={H - M.b + 18} textAnchor="middle">{v}%</text>)}
        {[0, 50, 100].map((v) => <text key={`y${v}`} className="tick" x={M.l - 8} y={sy(v) + 4} textAnchor="end">{v}%</text>)}
        <text className="axis-label" x={(W + M.l) / 2} y={H - 4} textAnchor="middle">What the model said</text>
      </svg>
      <figcaption className="note">On the dashed line, “70%” means teams win 70% of the time. Ours sits close, a little too confident at the edges.</figcaption>
    </figure>
  );
}

function Accuracy({ site }: { site: Site }) {
  const rows = site.model.by_minute;
  const maxM = rows[rows.length - 1]?.m ?? 60;
  const sx = (m: number) => M.l + (m / maxM) * (W - M.l - M.r);
  const sy = (v: number) => H - M.b - ((v - 50) / 50) * (H - M.t - M.b);
  return (
    <figure className="chart" style={{ margin: 0 }}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="How often the model calls the winner, by game minute">
        <g className="grid">{[50, 60, 70, 80, 90, 100].map((v) => <line key={v} x1={M.l} x2={W - M.r} y1={sy(v)} y2={sy(v)} />)}</g>
        <polyline fill="none" stroke="var(--arcane)" strokeWidth={2.5} points={rows.map((r) => `${sx(r.m)},${sy(r.acc)}`).join(" ")} />
        {[50, 75, 100].map((v) => <text key={v} className="tick" x={M.l - 8} y={sy(v) + 4} textAnchor="end">{v}%</text>)}
        {[0, 20, 40, 60].filter((m) => m <= maxM).map((m) => <text key={m} className="tick" x={sx(m)} y={H - M.b + 18} textAnchor="middle">{m} min</text>)}
        <text className="axis-label" x={(W + M.l) / 2} y={H - 4} textAnchor="middle">Game minute</text>
      </svg>
      <figcaption className="note">Calls the winner about 80% of the time by minute 30. Long games are the close ones, so it dips after.</figcaption>
    </figure>
  );
}

export function How({ site }: { site: Site }) {
  return (
    <>
      <section>
        <div className="wrap">
          <div className="section-head">
            <h1 style={{ fontSize: "var(--t-3xl)", fontWeight: 700 }}>How it works</h1>
            <p>Win rate tells you who bought an item and won. We want to know whether the item helped them win.</p>
          </div>
          <ol className="steps">
            <li><h3>Read the game state</h3><p>Every minute of {fmt(site.totals.matches)} ranked games: gold, XP, net worth, wards and buildings for all ten players.</p></li>
            <li><h3>Estimate win chance</h3><p>A model trained on those games gives each team's chance to win at any moment. It never sees items, so the item can't sneak into the answer.</p></li>
            <li><h3>Measure the change</h3><p>For each first core item: the buyer's win chance when they buy it, then when they upgrade it, sell it, or the game ends. Averaged over every buy.</p></li>
          </ol>
        </div>
      </section>

      <section style={{ borderTop: "1px solid var(--line)" }}>
        <div className="wrap two">
          <div>
            <div className="section-head"><h2>Can you trust the win chance?</h2></div>
            <Calibration site={site} />
          </div>
          <div>
            <div className="section-head"><h2>How often it calls the winner</h2></div>
            <Accuracy site={site} />
          </div>
        </div>
      </section>

      <section style={{ borderTop: "1px solid var(--line)" }}>
        <div className="wrap two">
          <div>
            <div className="section-head"><h2>What's in the data</h2></div>
            <dl className="facts num">
              <dt>Games</dt><dd>{fmt(site.totals.matches)} ranked All Pick, patch {site.scope.patch}</dd>
              <dt>Rank</dt><dd>Average {site.scope.rank} (about 4,000 MMR and up)</dd>
              <dt>Items scored</dt><dd>{fmt(site.totals.buys)} first core items</dd>
              <dt>First core item</dt><dd>{site.scope.item_rule}</dd>
              <dt>Model</dt><dd>Calls {site.model.accuracy.toFixed(0)}% of winners on unseen games, {site.model.ece.toFixed(1)}% calibration error</dd>
              <dt>Sure enough</dt><dd>An item needs {site.totals.min_support}+ buys, and a likely range that stays above or below zero</dd>
            </dl>
          </div>
          <div className="prose">
            <div className="section-head"><h2>What it can't tell you</h2></div>
            <p><strong>It's not cause and effect.</strong> We remove the “bought when already winning” effect, but not player skill or the enemy draft.</p>
            <p><strong>Small samples wobble.</strong> That's why every number carries a verdict, and thin ones say so.</p>
            <p><strong>Only the first core item, for now.</strong> Second and third items, timings by hero and enemy matchups come next.</p>
          </div>
        </div>
      </section>
    </>
  );
}
