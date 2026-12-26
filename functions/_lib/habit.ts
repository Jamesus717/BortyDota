import "../../site/static/usual.js";   // sets usualRow, shared with the cards
import type { Game } from "./stratz";

declare const usualRow: (posMinutes: HabitData["pos_minutes"], hero: number, position: number, key: string) => [number, number] | undefined;
declare const timingTargets: (posMinutes: HabitData["pos_minutes"], hero: number, position: number,
  games: { key: string; minute: number }[][], lateAt: number) => Omit<Target, "hero" | "pos">[];
declare const weekChallenges: (posMinutes: HabitData["pos_minutes"],
  games: { hero: number; position: number; start: number; buys: { key: string; minute: number }[] }[],
  at: number, n: number) => Challenge[];

export interface Challenge { hero: number; pos: number; key: string; minute: number; made: number; of: number; run: number }

// The one repeat habit across all of a player's cached games: the item they most often buy later than usual
// for the same hero and position. Reads ids, parts and pos_minutes from /data/report.json (site/report_data.py).
export const LATE_MINUTES = 3;   // the same limit as site/static/report.js (a test holds them together)
const PART_SECONDS = 180;        // as report.js: a part built straight into its bigger item isn't its own buy
const MIN_GAMES = 3;             // the item was bought (and could be compared) in at least this many games
const MIN_LATE = 2;

export interface HabitData {
  ids: Record<string, string>;
  parts: Record<string, string[]>;
  pos_minutes: Record<string, [number, number]>;  // "hero:pos:item" → [usual minute, buys]; thin samples left out
}

/** late of `of` games, `minutes` behind on average in the late ones; looked = games read. ids: those games. */
export interface Habit { key: string; late: number; of: number; minutes: number; looked: number; ids: number[] }

/** One game's buys as item keys, without the parts built straight into a bigger item. */
function coreBuys(data: HabitData, g: Game) {
  const buys = (g.buys ?? []).flatMap(([id, t]) => {
    const key = data.ids[String(id)];
    return key ? [{ key, t }] : [];
  });
  return buys.filter((b) => !buys.some((big) =>
    (data.parts[big.key] ?? []).includes(b.key) && big.t >= b.t && big.t - b.t <= PART_SECONDS));
}

export interface Target { hero: number; pos: number; key: string; usual: number; you: number; games: number; late: boolean }

/** The free plan's one timing target: on the most played hero, the item furthest behind its usual minute.
 *  Picked here so no other item ever leaves the server. Fields by name: no buys, no match ids. */
export function freeTarget(data: HabitData, games: Game[]): Target | undefined {
  const played = new Map<number, number>();
  for (const g of games) played.set(g.hero, (played.get(g.hero) ?? 0) + 1);
  const hero = [...played].sort((a, b) => b[1] - a[1])[0]?.[0];
  const all = [1, 2, 3, 4, 5].flatMap((pos) => {
    const own = games.filter((g) => g.hero === hero && g.position === pos)
      .map((g) => coreBuys(data, g).map(({ key, t }) => ({ key, minute: Math.max(0, t / 60) })));
    return timingTargets(data.pos_minutes, hero, pos, own, LATE_MINUTES).map((t) => ({ pos, ...t }));
  });
  const top = all.sort((a, b) => (b.you - b.usual) - (a.you - a.usual))[0];
  if (!top) return undefined;
  const { pos, key, usual, you, games: of, late } = top;
  return { hero, pos, key, usual, you, games: of, late };
}

/** The free plan's one challenge of the week (usual.js weekChallenges), picked and counted here: no buys, no match
 *  ids. null: too few games. */
export function freeChallenge(data: HabitData, games: Game[], at: number): Challenge | null {
  const slim = games.map((g) => ({ hero: g.hero, position: g.position ?? 0, start: g.start,
    buys: coreBuys(data, g).map(({ key, t }) => ({ key, minute: Math.max(0, t / 60) })) }));
  return weekChallenges(data.pos_minutes, slim, at, 1)[0] ?? null;
}

/** Per item: games it was bought (and could be compared) in, and the delays and ids of the late ones. */
function tally(data: HabitData, games: Game[]) {
  const items = new Map<string, { of: number; delays: number[]; ids: number[] }>();
  for (const g of games) {
    if (!g.position) continue;
    const seen = new Set<string>();
    for (const b of coreBuys(data, g)) {
      const usual = usualRow(data.pos_minutes, g.hero, g.position, b.key);
      if (!usual || seen.has(b.key)) continue;
      seen.add(b.key);
      const item = items.get(b.key) ?? { of: 0, delays: [], ids: [] };
      items.set(b.key, item);
      item.of += 1;
      const delay = Math.round(Math.max(0, b.t / 60)) - Math.round(usual[0]);   // whole minutes, as report.js shows them
      if (delay >= LATE_MINUTES) {
        item.delays.push(delay);
        item.ids.push(g.id);
      }
    }
  }
  return items;
}

/** One item in the games since the last visit: no minimum sample, the page shows the counts as they are. */
export function habitCount(data: HabitData, games: Game[], key: string): { late: number; of: number } | undefined {
  const item = tally(data, games).get(key);
  return item && { late: item.delays.length, of: item.of };
}

export function habit(data: HabitData, games: Game[]): Habit | null {
  const items = tally(data, games);
  const mean = (list: number[]) => list.reduce((s, v) => s + v, 0) / list.length;
  const worst = [...items]
    .filter(([, i]) => i.of >= MIN_GAMES && i.delays.length >= MIN_LATE && i.delays.length * 2 >= i.of)
    .sort(([, a], [, b]) => b.delays.length - a.delays.length || mean(b.delays) - mean(a.delays))[0];
  if (!worst) return null;
  const [key, i] = worst;
  return { key, late: i.delays.length, of: i.of, minutes: Math.round(mean(i.delays)), looked: games.length, ids: i.ids };
}
