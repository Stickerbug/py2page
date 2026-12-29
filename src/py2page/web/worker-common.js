// Standalone pages use a Blob worker. Extensions ship static scripts under their own origin.
function decode(text) {
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(text);
  const raw = atob(text);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

async function inflate(asset) {
  if (asset instanceof Blob) return new Uint8Array(await asset.arrayBuffer());
  if (asset.codec === "zstd") return unpackCompact(asset);
  if (asset.codec !== "gzip") throw Error("Unknown runtime format");
  const stream = new Blob([decode(asset.data)])
    .stream()
    .pipeThrough(new DecompressionStream("gzip"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

async function moduleFrom(name, readBytes) {
  // The only callers supply literal module names. Manifest V3 requires local code.
  if (self.location.protocol !== "blob:") return import("./" + name);
  const bytes = await readBytes(name);
  const source =
    bytes instanceof Blob && bytes.type === "text/javascript"
      ? bytes
      : new Blob([bytes], { type: "text/javascript" });
  const url = URL.createObjectURL(source);
  try {
    return await import(url);
  } finally {
    URL.revokeObjectURL(url);
  }
}
