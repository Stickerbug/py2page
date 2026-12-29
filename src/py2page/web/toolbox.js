// Keep the catalog small. Parse only the selected program's data and release
// all unselected blocks before the first worker is created.
function loadToolAssets(bundle) {
  const cache = new Map();
  function read(index) {
    if (!cache.has(index)) cache.set(index, JSON.parse($("asset-" + index).textContent));
    return cache.get(index);
  }
  for (const [key, value] of Object.entries(bundle.slots)) {
    bundle[key] = typeof value === "number"
      ? read(value)
      : Object.fromEntries(Object.entries(value).map(([k, slot]) => [k, read(slot)]));
  }
  delete bundle.slots;
  document.querySelectorAll("script[data-asset]").forEach((node) => node.remove());
}
