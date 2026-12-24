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

export interface VsRow { key: string; base: number; n: number; score: number; fallback: boolean }
export interface VsGroups { core: VsRow[]; best: VsRow[]; rare: VsRow[] }

/** The counter build page's own lists for this hero, role and lineup (site/static/draft.js scoreDraft + groupRows).
 *  pos "all" is the page without a role. */
export function vsGroups(file: HeroBuildFile, pos: string, enemies: number[]): VsGroups {
  const items = Object.fromEntries(Object.keys(file.draft).map((k) => [k, true]));
  const data = { hero: { [file.id]: file.draft }, items, vs: file.vs, vsAvg: file.vsAvg, roles: { [file.id]: file.roles ?? {} }, all: { [file.id]: file.all } };
  return draft.groupRows(draft.scoreDraft(data, file.id, enemies, pos === "all" ? undefined : pos));
}

const flat = (l: VsGroups) => [...l.core, ...l.best, ...l.rare];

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

/** The guide's categories, in shop order. vs: the page's lists for the founder variant, null for the standard one. */
function guideCats(file: HeroBuildFile, g: PositionGuide, vs: VsGroups | null, names: string[]) {
  const shown = new Set(vs ? flat(vs).map((r) => r.key) : []);
  const early = g.early.concat(g.boots ? [g.boots] : []).filter((k) => !shown.has(k));
  const keys = (rows: VsRow[]) => rows.map((r) => r.key);
  const cats: [string, string[]][] = [
    ["#DOTA_Item_Build_Starting_Items", g.start],
    ["Early (best ΔW)", early],
    ...(vs
      ? [[`Core on ${file.name}`, keys(vs.core)], [`Vs ${names.join(", ")}`, keys(vs.best)],
         ["Situational, few players buy it", keys(vs.rare)]] as [string, string[]][]
      : [[g.core_from === "path" ? "Core order (best ΔW path)" : "Core items (best ΔW)", g.core],
         ["Situational", g.situational]] as [string, string[]][]),
  ];
  // an empty category last: the site's name shows in the shop's guide panel
  return [...cats.filter(([, k]) => k.length), [SITE, []] as [string, string[]]];
}

export interface Preview { count: number; item: string | null; dir: "up" | "down" | null }

/** The free preview: what these enemies change in the founder guide, against the same guide with no enemies.
 *  Counts items only the enemies put in the lists (up) and items in both that changed places.
 *  "item" is the moved one with the largest enemy effect that points the way it moved. */
export function previewMoves(file: HeroBuildFile, pos: string, enemies: number[]): Preview {
  const rows = flat(vsGroups(file, pos, enemies));
  const before = flat(vsGroups(file, pos, [])).map((r) => r.key);
  const after = rows.map((r) => r.key);
  const move = (item: string, up: boolean) => ({ item, dir: up ? "up" as const : "down" as const });
  const was = before.filter((k) => after.includes(k));
  const moves = [
    ...after.filter((k) => !before.includes(k)).map((k) => move(k, true)),
    ...after.filter((k) => before.includes(k)).flatMap((k, i) => (was[i] === k ? [] : [move(k, was.indexOf(k) > i)])),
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
  const vs = enemies?.length ? vsGroups(file, pos, enemies) : null;
  const names = (enemies ?? []).map((id) => file.heroes[String(id)] || `hero ${id}`);

  const cats = guideCats(file, g, vs, names);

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
  const vsByKey = new Map((vs ? flat(vs) : []).map((r) => [r.key, r]));
  for (const [, keys] of cats) {
    for (const k of keys) {
      if (seen.has(k)) continue;
      seen.add(k);
      const t = g.tips[k], v = vsByKey.get(k);
      const parts: string[] = [];
      if (t) parts.push(`${POS_LABEL[pos]}: ΔW ${signed(t[0])} · ~${t[1]} min · ${buys(t[2])}`);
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
