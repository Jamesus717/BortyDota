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

/** One role's guide: item keys per category, plus [ΔW 5 min in points, minute, buys, 1 if the minute is an average] tooltips. */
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
  tips: Record<string, [number, number, number, number?]>;
}

export interface HeroBuildFile {
  id: number;
  hero: string;          // internal name without npc_dota_hero_, e.g. "ancient_apparition" (not the site slug)
  name: string;
  patch: string;
  rank: string;
  positions: Record<string, PositionGuide>;
  draft: Record<string, number[]>;   // item -> this hero's draft.json row [ΔW tenths, buys, raw, win rate, W, minute]
  roles?: Record<string, { g: number; i: Record<string, [number, number]> }>;   // draft-roles.json, this hero
  all?: { g: number; i: Record<string, number> } | null;
  vs: Record<string, Record<string, [number, number]>>; // item -> enemy id -> [ΔW tenths adjustment, buys]
  vsAvg?: Record<string, number> | null;               // draft.js vsAverages over the full table
  heroes: Record<string, string>;                      // hero id -> display name
}

export const POSITIONS = ["all", "1", "2", "3", "4", "5"] as const;
export const MAX_ENEMIES = 5;
export const SITE = DOMAIN;   // the live host (site_config.json base_url)
export const VS_NOTE =
  "Enemy effects are each item's ΔW against these heroes, compared with items in general, across all heroes in our data (per-hero enemy data isn't ready yet).";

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

export interface VsRow { key: string; base: number; n: number; score: number; fallback: boolean; adj: { n: number }[] }

/** What an item needs to appear in a lineup block. Shifts are in tenths of a point (score - base on the counter
 *  build page). The buys rule is that page's SOLID_BUYS, for the hero's buys and for every enemy cell. */
export const BLOCK_MIN_BUYS = 100;
export const BLOCK_MIN_SHIFT = 3;
export const AGAINST_MAX = 6;
export const WEAKER_MAX = 3;

/** The two lineup blocks, best (or worst) first. The guide file and the free preview both read this.
 *  Numbers come from the counter build page's scoreDraft; pos "all" is the page without a role. */
export function lineupBlocks(file: HeroBuildFile, pos: string, enemies: number[]): { against: VsRow[]; weaker: VsRow[] } {
  const items = Object.fromEntries(Object.keys(file.draft).map((k) => [k, true]));
  const data = { hero: { [file.id]: file.draft }, items, vs: file.vs, vsAvg: file.vsAvg, roles: { [file.id]: file.roles ?? {} }, all: { [file.id]: file.all } };
  const rows: (VsRow & { tier: string | null })[] = draft.scoreDraft(data, file.id, enemies, pos === "all" ? undefined : pos);
  const shift = (r: VsRow) => r.score - r.base;
  const trusted = rows.filter((r) => r.n >= BLOCK_MIN_BUYS && r.adj.every((a) => a.n >= BLOCK_MIN_BUYS));
  const g = file.positions[pos];
  const standard = new Set(g ? [...g.start, ...g.early, g.boots, ...g.core, ...g.situational] : []);
  return {
    // draft.js drops rarely bought Travel boots as a late upgrade, not a counter
    against: trusted.filter((r) => shift(r) >= BLOCK_MIN_SHIFT && !(r.tier === null && r.key.startsWith("travel_boots")))
      .sort((a, b) => shift(b) - shift(a)).slice(0, AGAINST_MAX),
    weaker: trusted.filter((r) => shift(r) <= -BLOCK_MIN_SHIFT && standard.has(r.key))
      .sort((a, b) => shift(a) - shift(b)).slice(0, WEAKER_MAX),
  };
}

/** KeyValues strings can't hold a double quote; keep them to one line too. */
export function kv(s: string): string {
  return `"${s.replace(/["\\]/g, "").replace(/[\r\n\t]+/g, " ")}"`;
}

export const SMALL_SAMPLE = 500;   // report_data.SMALL_HERO_BUYS: fewer buys on the hero = "smaller sample"
const buys = (n: number) => `${n.toLocaleString("en-GB")} buys${n < SMALL_SAMPLE ? " (smaller sample)" : ""}`;
// ASCII minus: safest in the game font. Zero has no sign.
const signed = (v: number) => {
  const s = Math.abs(v).toFixed(1);
  return s === "0.0" ? s : `${v > 0 ? "+" : "-"}${s}`;
};

const enemyWords = (v: number) => (signed(v) === "0.0" ? "no change from these enemies" : `${signed(v)} enemy effects`);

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

/** The guide's categories, in shop order: the standard guide, then the lineup blocks (founder variant only). */
function guideCats(g: PositionGuide, blocks: [string, VsRow[]][]) {
  const cats: [string, string[]][] = [
    ["#DOTA_Item_Build_Starting_Items", g.start],
    ["Early (best ΔW)", g.early.concat(g.boots ? [g.boots] : [])],
    [g.core_from === "path" ? "Core order (best ΔW path)" : "Core items (best ΔW)", g.core],
    ["Situational", g.situational],
    ...blocks.map(([name, rows]) => [name, rows.map((r) => r.key)] as [string, string[]]),
  ];
  // an empty category last: the site's name shows in the shop's guide panel
  return [...cats.filter(([, k]) => k.length), [SITE, []] as [string, string[]]];
}

export interface Preview { count: number; item: string | null; dir: "up" | "down" | null }

/** The free preview: how many items are in the founder guide's lineup blocks, and the first of them. */
export function previewLineup(file: HeroBuildFile, pos: string, enemies: number[]): Preview {
  const { against, weaker } = lineupBlocks(file, pos, enemies);
  const first = against[0] ?? weaker[0];
  return { count: against.length + weaker.length, item: first?.key ?? null, dir: first ? (against.length ? "up" : "down") : null };
}

/** The whole .build file. enemies: hero ids for the premium "vs this lineup" variant, else undefined. */
export function guideText(file: HeroBuildFile, pos: string, now: number, enemies?: number[]): string {
  const g = file.positions[pos];
  if (!g) throw new Error(`no ${pos} build for hero ${file.id}`);
  const vs = enemies?.length ? lineupBlocks(file, pos, enemies) : null;
  const names = (enemies ?? []).map((id) => file.heroes[String(id)] || `hero ${id}`);

  const these = names.length === 1 ? "this enemy" : `these ${names.length}`;
  const blocks: [string, VsRow[]][] = vs ? [[`Against ${names.join(", ")}`, vs.against], [`Weaker against ${these}`, vs.weaker]] : [];
  const cats = guideCats(g, blocks);
  const vsRows = blocks.flatMap(([, rows]) => rows);

  const games = g.games.toLocaleString("en-GB");
  const overview = [
    `Built by ${BRAND} from ${games} ranked games on ${file.name} (${POS_LABEL[pos]}), ${file.rank}, patch ${file.patch}.`,
    "Items are ranked by ΔW: how much the buyer's win chance moved in the 5 minutes after buying, on average. Linked to winning, not proof it causes it.",
    !vs ? "" : vsRows.length
      ? `This is the standard build, plus the items that gain or lose most against ${names.join(", ")}. ${VS_NOTE}`
      : `No change against ${names.join(", ")}: this is the standard build, because no item passes our sample and size rules against them. ${VS_NOTE}`,
    g.games < 300 ? "Smaller sample: under 300 games in this role, so treat it as rough." : "",
    `Hover an item for its ΔW, usual minute and sample. More at ${SITE}`,
  ].filter(Boolean).join(" ");

  const tips: string[] = [];
  const seen = new Set<string>();
  const vsByKey = new Map(vsRows.map((r) => [r.key, r]));
  for (const [, keys] of cats) {
    for (const k of keys) {
      if (seen.has(k)) continue;
      seen.add(k);
      const t = g.tips[k], v = vsByKey.get(k);
      const parts: string[] = [];
      if (t) parts.push(`${POS_LABEL[pos]}: ΔW ${signed(t[0])} · ~${t[1]} min${t[3] ? " avg" : ""} · ${buys(t[2])}`);
      if (v) parts.push(`vs this lineup ${signed(v.score / 10)} = ${signed(v.base / 10)} on ${file.name} (${v.fallback || !file.roles?.[pos] ? "all roles" : POS_LABEL[pos]}) ${enemyWords((v.score - v.base) / 10)} · ${buys(v.n)}`);
      if (parts.length) tips.push(`\t\t\t${kv(`item_${k}`)}\t\t${kv(parts.join(" · "))}`);
    }
  }

  const L: string[] = [
    `"guidedata"`, "{",
    `\t"Hero"\t\t${kv(`npc_dota_hero_${file.hero}`)}`,
    `\t"Title"\t\t${kv(guideTitle(file, pos, !!vs))}`,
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
