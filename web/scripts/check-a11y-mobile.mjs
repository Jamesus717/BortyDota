// Local a11y + mobile check. Serves site/dist (build it first: python site/build_site.py)
// and checks a sample of pages at 375 px and 1280 px with Playwright + axe-core.
// Usage: npm run check-a11y-mobile   (needs a Playwright Chromium: npx playwright install chromium)
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import AxeBuilder from "@axe-core/playwright";

const DIST = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../site/dist");
const ALL_PAGES = [
  "/", "/search/", "/how-it-works/", "/how-dw-works/", "/glossary/", "/heroes/", "/heroes/role/support/", "/tiers/", "/tiers/role/carry/", "/compare/", "/compare-items/", "/counter/",
  "/embed/hero/axe/", "/embed/hero/pudge/", "/heroes/abaddon/", "/heroes/alchemist/", "/heroes/sniper/", "/heroes/axe/", "/heroes/pudge/",
  "/items/aeon-disk/", "/items/armlet/", "/items/aether-lens/",
];
// One pre-built compare pair, whichever the build chose (the popular pairs depend on the data).
const pair = fs.existsSync(path.join(DIST, "compare/index.html")) && /href="(\/compare\/[^"]+-vs-[^"]+\/)"/.exec(fs.readFileSync(path.join(DIST, "compare/index.html"), "utf8"));
if (pair) ALL_PAGES.push(pair[1]);
const ipair = fs.existsSync(path.join(DIST, "compare-items/index.html")) && /href="(\/compare-items\/[^"]+-vs-[^"]+\/)"/.exec(fs.readFileSync(path.join(DIST, "compare-items/index.html"), "utf8"));
if (ipair) ALL_PAGES.push(ipair[1]);
const PAGES = process.env.A11Y_PAGES ? process.env.A11Y_PAGES.split(",") : ALL_PAGES; // A11Y_PAGES=/,/heroes/axe/ to run a subset
const VIEWPORTS = [{ name: "375", width: 375, height: 800 }, { name: "1280", width: 1280, height: 900 }];
const MIN_TAP = 44, MIN_FONT = 14;
const TYPES = { ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".xml": "application/xml", ".txt": "text/plain" };

const server = http.createServer((req, res) => {
  let p = decodeURIComponent(new URL(req.url, "http://x").pathname);
  let f = path.join(DIST, p);
  if (!f.startsWith(DIST)) { res.writeHead(403).end(); return; }
  if (fs.existsSync(f) && fs.statSync(f).isDirectory()) f = path.join(f, "index.html");
  if (!fs.existsSync(f)) { res.writeHead(404, { "content-type": "text/html" }).end("not found"); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" }).end(fs.readFileSync(f));
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}`;

const launch = process.env.A11Y_CHANNEL ? { channel: process.env.A11Y_CHANNEL } : {};
const browser = await chromium.launch(launch);
const problems = [];
for (const vp of VIEWPORTS) {
  const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, hasTouch: vp.width < 600 });
  for (const url of PAGES) {
    if (!fs.existsSync(path.join(DIST, url, "index.html"))) { problems.push(`${vp.name} ${url}: page not in site/dist`); continue; }
    const page = await ctx.newPage();
    await page.goto(base + url, { waitUntil: "load" });
    const tag = `${vp.name} ${url}`;

    const axe = await new AxeBuilder({ page }).analyze();
    for (const v of axe.violations.filter((v) => ["serious", "critical"].includes(v.impact)))
      problems.push(`${tag}: axe ${v.impact} ${v.id} (${v.nodes.length}) e.g. ${v.nodes[0].target.join(" ")}`);

    const dom = await page.evaluate(({ MIN_TAP, MIN_FONT }) => {
      const out = { overflow: null, small: [], font: [] };
      const de = document.documentElement;
      if (de.scrollWidth > de.clientWidth + 1) {
        const w = de.clientWidth;
        const cul = [...document.body.querySelectorAll("*")].filter((e) => e.getBoundingClientRect().right > w + 1 && !e.closest(".table-wrap, .scroll, [data-scroll]") && getComputedStyle(e).position !== "fixed")
          .slice(0, 3).map((e) => e.tagName.toLowerCase() + (e.className ? "." + String(e.className).split(" ")[0] : ""));
        out.overflow = `scrollWidth ${de.scrollWidth} > ${w}; e.g. ${cul.join(", ")}`;
      }
      const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none"; };
      const sel = (e) => e.tagName.toLowerCase() + (e.className ? "." + String(e.className).trim().split(/\s+/)[0] : "") + `"${(e.textContent || e.getAttribute("aria-label") || "").trim().slice(0, 20)}"`;
      // Tap targets. Links inside running text are exempt (WCAG 2.5.8 inline exception).
      for (const e of document.querySelectorAll("a[href], button, input:not([type=hidden]), select, textarea, summary, [role=button]")) {
        if (!vis(e) || e.closest(".sr-only") || e.getBoundingClientRect().right <= 0 || getComputedStyle(e).clipPath !== "none") continue; // skip link is parked off-screen until focused; the header Search button is visually hidden
        if (e.matches("a") && getComputedStyle(e).display === "inline" && e.closest("p, li, td, dd, figcaption")) continue;
        const r = e.getBoundingClientRect();
        if (r.width < MIN_TAP - 0.5 || r.height < MIN_TAP - 0.5) out.small.push(`${sel(e)} ${Math.round(r.width)}x${Math.round(r.height)}`);
      }
      // Body text size: every visible text node's parent.
      const seen = new Set();
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      for (let n; (n = walker.nextNode()); ) {
        if (!n.textContent.trim()) continue;
        const e = n.parentElement;
        if (!e || seen.has(e) || !vis(e) || e.closest("script, style, svg, .sr-only, .mark i, .hsearch button")) continue;
        seen.add(e);
        const fs = parseFloat(getComputedStyle(e).fontSize);
        if (fs < MIN_FONT - 0.01) out.font.push(`${sel(e)} ${fs}px`);
      }
      return out;
    }, { MIN_TAP, MIN_FONT });
    if (dom.overflow) problems.push(`${tag}: sideways scroll: ${dom.overflow}`);
    const uniq = (a) => [...new Set(a)];
    if (vp.width < 600) {
      const s = uniq(dom.small); if (s.length) problems.push(`${tag}: ${s.length} tap targets < ${MIN_TAP}px e.g. ${s.slice(0, 10).join("; ")}`);
    }
    const f = uniq(dom.font); if (f.length) problems.push(`${tag}: ${f.length} text elements < ${MIN_FONT}px e.g. ${f.slice(0, 10).join("; ")}`);
    await page.close();
  }
  await ctx.close();
}
await browser.close();
server.close();
if (problems.length) { console.log(problems.join("\n")); console.log(`\nFAIL: ${problems.length} problem(s)`); process.exit(1); }
console.log(`OK: ${PAGES.length} pages x ${VIEWPORTS.length} viewports`);
