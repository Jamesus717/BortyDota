import { json, redirect, type Handler } from "../_lib/env";
import { clearCookie, clearHint } from "../_lib/session";

// POST /auth/logout. Only POST: a GET could be forced cross-site (an <img> tag).
export const onRequest: Handler = async ({ request }) => {
  if (request.method !== "POST") return json({ error: "use POST" }, 405, { allow: "POST" });
  return redirect("/", [clearCookie, clearHint]);
};
