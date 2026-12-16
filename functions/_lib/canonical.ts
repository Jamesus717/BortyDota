// One address for the site: old and www hosts get a 301 to base_url (site/site_config.json, the same value the
// build puts in canonical tags and the sitemap). Branch and preview deploys (*.dotawpa.pages.dev) and localhost
// are left alone, so previews keep working.
import config from "../../site/site_config.json";

const BASE = new URL(config.base_url);
/** Hosts that move to BASE: the old production host, and www. of BASE. */
export const MOVED_HOSTS = new Set([...(config.old_hosts ?? []), `www.${BASE.host}`].map(h => h.toLowerCase()));

/** The URL to send this request to, or null to serve it here.
 *  Only GET and HEAD move: a redirected POST loses its body. /api/ and /auth/ are never moved, so the Stripe
 *  webhook (Stripe doesn't follow redirects) and a Steam sign-in already in flight keep working on the old host. */
export function movedTo(url: URL, method: string): string | null {
  if (url.host === BASE.host || !MOVED_HOSTS.has(url.host.toLowerCase())) return null;
  if (method !== "GET" && method !== "HEAD") return null;
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/auth/")) return null;
  return `${BASE.origin}${url.pathname}${url.search}`;
}
