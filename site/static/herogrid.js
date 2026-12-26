/* "Keep my own grids" on /tiers/: add the BortyDota grid to the visitor's own hero_grid_config.json.
   Everything happens in the browser; the file is never sent anywhere. */

const MAX_BYTES = 2000000;                       // real grid files are a few tens of KB
const OURS = /^BortyDota \d+\.\d+[a-z]?$/;       // only our own older grids are replaced
const NOT_GRID = "That is not a Dota hero grid file. Choose your hero_grid_config.json.";

/* Text of the visitor's file + our parsed file -> text of the merged file. Throws a plain message. */
function mergeGrid(text, ours) {
  if (text.length > MAX_BYTES) throw new Error("That file is too big to be a hero grid file.");
  let own;
  try { own = JSON.parse(text.replace(/^\uFEFF/, "")); } catch { throw new Error(NOT_GRID); }
  const grid = c => c && typeof c.config_name === "string" && Array.isArray(c.categories);
  if (!own || !Array.isArray(own.configs) || !own.configs.every(grid)) throw new Error(NOT_GRID);
  const configs = own.configs.filter(c => !OURS.test(c.config_name)).concat(ours.configs);
  return JSON.stringify({ ...own, version: own.version ?? ours.version, configs }, null, "\t");
}

function setupMerge(box) {
  const input = box.querySelector("input[type=file]");
  const status = box.querySelector("[data-grid-status]");
  input.addEventListener("change", async () => {
    const file = input.files[0];
    if (!file) return;
    status.textContent = "";
    try {
      if (file.size > MAX_BYTES) throw new Error("That file is too big to be a hero grid file.");
      const res = await fetch(box.dataset.gridMerge).catch(() => null);
      if (!res || !res.ok) throw new Error("Could not load our grid. Check your connection and try again.");
      const merged = mergeGrid(await file.text(), await res.json());
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([merged], { type: "application/json" }));
      link.download = "hero_grid_config.json";
      link.textContent = "Download it again";
      status.textContent = "Done: your grids plus ours are in the downloaded hero_grid_config.json. ";
      status.append(link);
      link.click();
    } catch (err) {
      status.textContent = err.message;
    }
    input.value = "";                              // so the same file can be chosen again
  });
  box.hidden = false;
}

if (typeof module !== "undefined") module.exports = { mergeGrid, MAX_BYTES };

if (typeof document !== "undefined") document.querySelectorAll("[data-grid-merge]").forEach(setupMerge);
