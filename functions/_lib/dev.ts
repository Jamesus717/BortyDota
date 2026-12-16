// Local test flag for premium features. DEV_TEST_MODE=1 goes in .dev.vars (gitignored) only, never in Cloudflare.
// It also needs a localhost request, so a stray variable on a deployed site still does nothing.
import type { Env } from "./env";

export const DEV_STEAM_ID = "7656119" + "7960265729";   // account id 1: a made-up local tester

export function devMode(env: Partial<Env>, request: Request): boolean {
  if (env.DEV_TEST_MODE !== "1") return false;
  const host = new URL(request.url).hostname;
  return host === "localhost" || host === "127.0.0.1";
}
