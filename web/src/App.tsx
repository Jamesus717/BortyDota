import { useEffect, useState } from "react";
import type { Site } from "./data";
import { loadSite } from "./data";
import { useRoute } from "./router";
import { Home } from "./pages/Home";
import { Heroes } from "./pages/Heroes";
import { HeroPage } from "./pages/HeroPage";
import { Items } from "./pages/Items";
import { How } from "./pages/How";

const LINKS = [["/heroes", "Heroes"], ["/items", "Items"], ["/how", "How it works"]] as const;

export function App() {
  const route = useRoute();
  const [site, setSite] = useState<Site | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { loadSite().then(setSite, (e) => setError(String(e.message ?? e))); }, []);

  useEffect(() => {
    const page = route.startsWith("/hero/") ? site?.heroes.find((h) => `/hero/${h.slug}` === route)?.name
      : LINKS.find(([p]) => p === route)?.[1];
    document.title = page ? `${page}: DotaWPA` : "DotaWPA: items that actually win";
  }, [route, site]);

  let page = null;
  if (site) {
    if (route.startsWith("/hero/")) page = <HeroPage key={route} site={site} slug={route.slice(6)} />;
    else if (route === "/heroes") page = <Heroes site={site} />;
    else if (route === "/items") page = <Items site={site} />;
    else if (route === "/how") page = <How site={site} />;
    else page = <Home site={site} />;
  }

  return (
    <>
      <a className="sr-only" href="#main">Skip to content</a>
      <header className="nav">
        <div className="wrap">
          <a className="mark" href="#/" aria-label="DotaWPA home"><span className="glyph" aria-hidden="true">ΔW</span><span className="word">DotaWPA</span></a>
          <nav className="nav-links" aria-label="Main">
            {LINKS.map(([p, l]) => (
              <a key={p} href={`#${p}`} aria-current={route === p || (p === "/heroes" && route.startsWith("/hero/")) ? "page" : undefined}>{l}</a>
            ))}
          </nav>
        </div>
      </header>
      <main id="main">
        {error && <div className="wrap empty">{error} Run <code>npm run data</code> to build it, then reload.</div>}
        {!site && !error && <div className="wrap empty" aria-live="polite">Loading the numbers…</div>}
        {page}
      </main>
      {site && (
        <footer>
          <div className="wrap num">
            <span>Ranked All Pick, {site.scope.rank}, patch {site.scope.patch}. Updated {new Date(site.generated).toLocaleDateString("en-GB")}.</span>
            <span>Match data from OpenDota. Dota 2 and its art belong to Valve. Not affiliated with Valve.</span>
          </div>
        </footer>
      )}
    </>
  );
}
