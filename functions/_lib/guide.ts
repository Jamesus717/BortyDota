// In-game Dota 2 guide files (.build) for GET /api/build. Pure functions only, so vitest can check them
// against a fixture and a golden file (tests/profiles/guide.test.ts).
//
// The file is Valve KeyValues text, root "guidedata", the same shape the game's own guide editor saves
// (checked against public guide files on 2026-12-14). Category names are free text. Item names are
// "item_<key>": our item keys are dotaconstants keys, which are the game's names without "item_".
// The input is /data/builds/<hero id>.json, written at build time by site/guide_data.py.

// @ts-ignore: the counter build page's plain script; its listing rule is shared, not copied
import draft from "../../site/static/draft.js";
import { BRAND, DOMAIN } from "./brand";

/** One role's guide: item keys per category, plus [ΔW 5 min in points, minute, buys] tooltips. */
export interface PositionGuide {
  games: number;
  start: string[];
  start_n: number;
  early: string[];
  core: string[];
  core_from: "path" | "items";
  core_n: number;
  boots: string | null;
  situational: string[];
  tips: Record<string, [number, number, number]>;
}

export interface HeroBuildFile {
  id: number;
  hero: string;          // internal name without npc_dota_hero_, e.g. "ancient_apparition" (not the site slug)
  name: string;
  patch: string;
  rank: string;
  positions: Record<string, PositionGuide>;
  draft: Record<string, [number, number, number?]>;   // item -> [ΔW tenths on this hero, buys, buy share]
  vs: Record<string, Record<string, [number, number]>>; // item -> enemy id -> [ΔW tenths adjustment, buys]
  heroes: Record<string, string>;                      // hero id -> display name
}

export const POSITIONS = ["all", "1", "2", "3", "4", "5"] as const;
export const MAX_ENEMIES = 5;
export const VS_TOP = 6;
export const VS_MIN_BUYS = 100;   // draft.js SOLID_BUYS
export const SITE = DOMAIN;   // the live host (site_config.json base_url)
export const VS_NOTE =
  "Enemy effects are each item's ΔW against these heroes across all heroes in our data (per-hero enemy data isn't ready yet).";

const POS_LABEL: Record<string, string> = { all: "all roles", 1: "pos 1", 2: "pos 2", 3: "pos 3", 4: "pos 4", 5: "pos 5" };

export type Parsed<T> = { ok: true; value: T } | { ok: false; error: string };

/** hero=<id>: a positive whole number. */
export function parseHero(raw: string | null): Parsed<number> {
  if (!raw || !/^\d{1,3}$/.test(raw) || Number(raw) < 1) return { ok: false, error: "bad hero" };
  return { ok: true, value: Number(raw) };
}

/** pos=<all|1-5>, default all. */
export function parsePos(raw: string | null): Parsed<string> {
  const pos = raw ?? "all";
  return (POSITIONS as readonly string[]).includes(pos) ? { ok: true, value: pos } : { ok: false, error: "bad pos" };
}

/** vs=<id,id,...>: 1 to 5 different hero ids, none of them the player's hero. null when the parameter is absent. */
export function parseVs(raw: string | null, hero: number): Parsed<number[]> | null {
  if (raw === null) return null;
  const parts = raw.split(",");
  if (!parts.length || parts.length > MAX_ENEMIES || parts.some((p) => !/^\d{1,3}$/.test(p) || Number(p) < 1)) {
    return { ok: false, error: "bad vs" };
  }
  const ids = parts.map(Number);
  if (new Set(ids).size !== ids.length || ids.includes(hero)) return { ok: false, error: "bad vs" };
  return { ok: true, value: ids };
}

export interface VsRow { key: string; base: number; n: number; score: number }

/** The counter build tool's maths (site/static/draft.js scoreDraft): ΔW on this hero plus each item's ΔW against
 *  each enemy, in tenths. Only items with VS_MIN_BUYS+ buys on the hero that the page
 *  would list (draft.js itemTier). Best first; ties by key, so it's stable. */
export function scoreVs(file: HeroBuildFile, enemies: number[]): VsRow[] {
  return Object.entries(file.draft)
    .filter(([, row]) => row[1] >= VS_MIN_BUYS)
    .map(([key, row]) => {
      const adj = enemies.reduce((s, id) => s + ((file.vs[key] || {})[String(id)]?.[0] ?? 0), 0);
      return { key, base: row[0], n: row[1], score: row[0] + adj, listed: draft.itemTier(key, row[2] ?? null, adj) !== null };
    })
    .filter((r) => r.listed)
    .map(({ listed: _, ...r }) => r)
    .sort((a, b) => b.score - a.score || (a.key < b.key ? -1 : 1));
}

/** KeyValues strings can't hold a double quote; keep them to one line too. */
export function kv(s: string): string {
  return `"${s.replace(/["\\]/g, "").replace(/[\r\n\t]+/g, " ")}"`;
}

export const SMALL_SAMPLE = 500;   // report_data.SMALL_HERO_BUYS: fewer buys on the hero = "smaller sample"
const buys = (n: number) => `${n.toLocaleString("en-GB")} buys${n < SMALL_SAMPLE ? " (smaller sample)" : ""}`;
const signed = (v: number) => `${v >= 0 ? "+" : "-"}${Math.abs(v).toFixed(1)}`;   // ASCII minus: safest in the game font

export function guideTitle(file: HeroBuildFile, pos: string, vs: boolean): string {
  return `${BRAND} ${file.name} ${POS_LABEL[pos]}${vs ? " vs lineup" : ""}`;
}

/** The download's file name: <internal hero name>_<unix time>.build. */
export function fileName(file: HeroBuildFile, now: number): string {
  return `${file.hero.replace(/[^a-z0-9_]/g, "")}_${Math.floor(now)}.build`;
}

function role(file: HeroBuildFile, pos: string): string {
  let p = pos;
  if (p === "all") {   // the hero's most played role decides
    p = Object.entries(file.positions).filter(([k]) => k !== "all").sort((a, b) => b[1].games - a[1].games)[0]?.[0] ?? "1";
  }
  return Number(p) >= 4 ? "#DOTA_HeroGuide_Role_Support" : "#DOTA_HeroGuide_Role_Core";
}

/** The guide's categories, in shop order. vs: the lineup scores for the founder variant, null for the standard one. */
function guideCats(g: PositionGuide, vs: VsRow[] | null, names: string[]) {
  const cats: [string, string[]][] = [];
  if (g.start.length) cats.push(["#DOTA_Item_Build_Starting_Items", g.start]);
  let picks: string[] = [];
  if (vs) {   // the best adds (score above 0) that these enemies raise; items the core order and boots hold aren't repeated
    const held = new Set([...g.core, ...(g.boots ? [g.boots] : [])]);
    picks = vs.filter((r) => !held.has(r.key) && r.score > r.base && r.score > 0).slice(0, VS_TOP).map((r) => r.key);
    if (picks.length) cats.push([`Vs ${names.join(", ")}`, picks]);
  }
  const early = g.early.concat(g.boots ? [g.boots] : []);
  if (early.length) cats.push(["Early (best ΔW)", early]);
  if (g.core.length) cats.push([g.core_from === "path" ? "Core order (best ΔW path)" : "Core items (best ΔW)", g.core]);
  let situational = g.situational;
  if (vs) {   // drop what the Vs list already shows, then reorder by the score; items without a draft row go last
    situational = situational.filter((k) => !picks.includes(k));
    const rank = new Map(vs.map((r, i) => [r.key, i]));
    situational = [...situational].sort((a, b) => (rank.get(a) ?? 1e9) - (rank.get(b) ?? 1e9));
  }
  if (situational.length) cats.push([vs ? "Situational (best vs this lineup first)" : "Situational", situational]);
  cats.push([SITE, []]);   // an empty category: the site's name shows in the shop's guide panel
  return { cats, picks, situational };
}

export interface Preview { count: number; item: string | null; dir: "up" | "down" | null }

/** The free preview: what these enemies change in the founder guide. Every item in the Vs list counts (up), since
 *  only the enemies put it there, plus items reordered within Situational compared with no enemies.
 *  "item" is the moved one with the largest enemy effect that points the way it moved. */
export function previewMoves(file: HeroBuildFile, pos: string, enemies: number[]): Preview {
  const g = file.positions[pos];
  const rows = scoreVs(file, enemies);
  const before = guideCats(g, scoreVs(file, []), []);
  const after = guideCats(g, rows, []);
  const move = (item: string, up: boolean) => ({ item, dir: up ? "up" as const : "down" as const });
  const reordered = (a: string[], b: string[]) => {   // same list, with and without enemies
    const was = a.filter((k) => b.includes(k));
    return b.filter((k) => a.includes(k)).flatMap((k, i) => (was[i] === k ? [] : [move(k, was.indexOf(k) > i)]));
  };
  const moves = [
    ...after.picks.map((k) => move(k, true)),
    ...reordered(before.situational, after.situational),
  ];
  const effect = new Map(rows.map((r) => [r.key, r.score - r.base]));
  const by = (m: { item: string; dir: "up" | "down" }) => (effect.get(m.item) ?? 0) * (m.dir === "up" ? 1 : -1);
  const big = moves.filter((m) => by(m) > 0).sort((a, b) => by(b) - by(a))[0];
  return { count: moves.length, item: big?.item ?? null, dir: big?.dir ?? null };
}

/** The whole .build file. enemies: hero ids for the premium "vs this lineup" variant, else undefined. */
export function guideText(file: HeroBuildFile, pos: string, now: number, enemies?: number[]): string {
  const g = file.positions[pos];
  if (!g) throw new Error(`no ${pos} build for hero ${file.id}`);
  const vs = enemies?.length ? scoreVs(file, enemies) : null;
  const names = (enemies ?? []).map((id) => file.heroes[String(id)] || `hero ${id}`);

  const { cats, picks } = guideCats(g, vs, names);

  const games = g.games.toLocaleString("en-GB");
  const overview = [
    `Built by ${BRAND} from ${games} ranked games on ${file.name} (${POS_LABEL[pos]}), ${file.rank}, patch ${file.patch}.`,
    "Items are ranked by ΔW: how much the buyer's win chance moved in the 5 minutes after buying, on average. Linked to winning, not proof it causes it.",
    vs ? `Tuned against ${names.join(", ")}. ${VS_NOTE}` : "",
    g.games < 300 ? "Smaller sample: under 300 games in this role, so treat it as rough." : "",
    `Hover an item for its ΔW, usual minute and sample. More at ${SITE}`,
  ].filter(Boolean).join(" ");

  const tips: string[] = [];
  const seen = new Set<string>();
  const vsByKey = new Map((vs ?? []).map((r) => [r.key, r]));
  for (const [, keys] of cats) {
    for (const k of keys) {
      if (seen.has(k)) continue;
      seen.add(k);
      const t = g.tips[k], v = vsByKey.get(k);
      const parts: string[] = [];
      if (t) parts.push(`${POS_LABEL[pos]}: ΔW ${signed(t[0])} · ~${t[1]} min · ${buys(t[2])}`);
      if (v) parts.push(`vs this lineup ${signed(v.score / 10)} = ${signed(v.base / 10)} on ${file.name} (all roles) + enemy effects · ${buys(v.n)}`);
      if (parts.length) tips.push(`\t\t\t${kv(`item_${k}`)}\t\t${kv(parts.join(" · "))}`);
    }
  }

  const L: string[] = [
    `"guidedata"`, "{",
    `\t"Hero"\t\t${kv(`npc_dota_hero_${file.hero}`)}`,
    `\t"Title"\t\t${kv(guideTitle(file, pos, picks.length > 0))}`,
    `\t"Role"\t\t${kv(role(file, pos))}`,
    `\t"GameplayVersion"\t\t${kv(file.patch)}`,
    `\t"Overview"\t\t${kv(overview)}`,
    `\t"GuideRevision"\t\t"1"`,
    `\t"GuideFormatVersion"\t\t"2"`,
    `\t"TimeUpdated"\t\t"${hex(now)}"`,
    "\t\"ItemBuild\"", "\t{", "\t\t\"Items\"", "\t\t{",
  ];
  for (const [name, keys] of cats) {
    L.push(`\t\t\t${kv(name)}`, "\t\t\t{");
    for (const k of keys) L.push(`\t\t\t\t"item"\t\t${kv(`item_${k}`)}`);
    L.push("\t\t\t}");
  }
  L.push("\t\t}", "\t\t\"ItemTooltips\"", "\t\t{", ...tips, "\t\t}", "\t}", "}", "");
  return L.join("\n");
}

/** Valve writes times as 0x + 16 hex digits. */
function hex(now: number): string {
  return `0x${Math.floor(now).toString(16).toUpperCase().padStart(16, "0")}`;
}
