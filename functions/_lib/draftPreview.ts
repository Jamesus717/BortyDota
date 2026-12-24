// A shared /draft/?hero=…&vs=… link names its lineup in Discord and Reddit previews.
// Picks are read the way site/static/draft.js parsePicks reads them, and only names from our own hero list are written.
import { BRAND } from "./brand";

const MAX_QUERY = 500;   // a full lineup is well under 200 characters

export function hasLineup(url: URL): boolean {
  return url.pathname === "/draft/" && url.search.length <= MAX_QUERY && url.searchParams.has("hero");
}

/** "Juggernaut items against Axe and Lion", or null when there is no known hero to name. */
export function lineupText(params: URLSearchParams, heroes: Record<string, string>): string | null {
  const known = (slug: string | null) => (slug && Object.hasOwn(heroes, slug) ? slug : null);
  const mine = known(params.get("hero"));
  if (!mine) return null;
  const vs = [...new Set((params.get("vs") || "").split(",").filter(s => known(s) && s !== mine))].slice(0, 5);
  const names = vs.map(s => heroes[s]);
  const against = names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0];
  return against ? `${heroes[mine]} items against ${against}` : `${heroes[mine]} items`;
}

const esc = (s: string) => s.replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);

/** The page with its <title>, Open Graph and Twitter titles and descriptions naming the lineup. */
export function rewriteHead(html: string, text: string): string {
  const title = esc(`${text} | ${BRAND}`);
  const desc = esc(`${text}: Dota 2 items ranked by the win chance they add, with honest sample sizes.`);
  return html
    .replace(/<title>[^<]*<\/title>/, () => `<title>${title}</title>`)
    .replace(/(<meta (?:property="og|name="twitter):(title|description)" content=")[^"]*"/g,
             (_m, start: string, kind: string) => `${start}${kind === "title" ? title : desc}"`);
}
