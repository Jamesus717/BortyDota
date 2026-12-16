// Types and helpers for web/public/stats/site.json (built by scripts/export_data.py).

export type ItemStat = {
  key: string;
  dw: number;        // ΔW, win % points (match-balanced)
  lo: number | null; // 95% range low
  hi: number | null; // 95% range high
  wr: number;        // raw win rate %
  w0: number;        // win % when bought
  n: number;         // buys
  matches: number;
};

export type Hero = {
  id: string;
  slug: string;
  name: string;
  attr: string;
  img: string;
  buys: number;
  focus: boolean;
};

export type TimingCell = { dw: number; n: number; lo: number | null; hi: number | null };

export type Site = {
  generated: string;
  scope: { patch: string; rank: string; mode: string; item_rule: string };
  totals: { matches: number; buys: number; heroes: number; min_support: number };
  model: {
    accuracy: number;
    ece: number;
    cf_accuracy: number;
    cf_ece: number;
    by_minute: { m: number; acc: number }[];
    calibration: { p: number; won: number; n: number }[];
  };
  items: Record<string, { name: string; cost: number; img: string }>;
  overall: ItemStat[];
  heroes: Hero[];
  by_hero: Record<string, ItemStat[]>;
  timing: Record<string, Record<string, TimingCell>>;
};

let cache: Promise<Site> | null = null;
export function loadSite(): Promise<Site> {
  cache ??= fetch("./stats/site.json").then((r) => {
    if (!r.ok) throw new Error(`Couldn't load the stats file (HTTP ${r.status}).`);
    return r.json();
  });
  return cache;
}

/** How sure we are about one ΔW figure. Drives colour and the label everywhere. */
export type Verdict = "helps" | "hurts" | "unsure" | "thin";

export function verdict(s: ItemStat, minSupport: number): Verdict {
  if (s.n < minSupport || s.lo == null || s.hi == null) return "thin";
  if (s.lo > 0) return "helps";
  if (s.hi < 0) return "hurts";
  return "unsure";
}

export const verdictLabel: Record<Verdict, string> = {
  helps: "Clearly helps",
  hurts: "Clearly hurts",
  unsure: "Not sure yet",
  thin: "Too few games",
};

export const signed = (v: number, d = 1) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(d)}`;
export const fmt = (v: number) => v.toLocaleString("en-GB");
