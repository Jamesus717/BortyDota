// The brand for the Functions, from the same site/site_config.json the build reads (site/brand.py).
// BortyDota since 2026-12-16. The domain follows base_url, so a domain move is a config change.
import config from "../../site/site_config.json";

/** "BortyDota": guide file titles and the in-game "Built by" line. */
export const BRAND: string = config.name;
/** The live host, e.g. "secretstats.co.uk" until the move, then "bortydota.com". */
export const DOMAIN: string = new URL(config.base_url).host;
