# DotaWPA website

The player-facing site: pick a hero, see which first core item really changes your chance to win.

## Run it

```
cd web
npm install
npm run dev
```

Open http://localhost:5173

## Refresh the numbers

After a new pipeline build, export fresh data for the site (from the project folder):

```
.venv\Scripts\python web\scripts\export_data.py
```

It writes `web/public/stats/site.json`: aggregated numbers only, no match IDs or player data.

## Build for hosting

```
cd web
npm run build
```

Upload the `web/dist` folder to any static host (GitHub Pages, Netlify, Cloudflare Pages).

## Notes

- The 3D Blink Dagger, Battle Fury and Black King Bar are hand-built from shapes in `src/three/models.tsx`, not game files. Other items show as a crystal with their icon.
- Add `?still` to the URL to freeze the 3D (also happens automatically with "reduce motion").
- Item and hero images load from Valve's CDN, like other Dota stats sites. Check Valve's terms before charging money.
