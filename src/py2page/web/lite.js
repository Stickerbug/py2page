// Lite fetches only build-pinned public files, before starting any Python worker.
let retryRuntime = false;
async function fetchRuntime(signal) {
  const entries = Object.entries(bundle.remote);
  const cache = retryRuntime ? "reload" : "force-cache";
  retryRuntime = true;
  try {
    const files = await Promise.all(
      entries.map(async ([name, source]) => {
        const request = new Request(source.url, {
          credentials: "omit",
          redirect: "error",
          referrerPolicy: "no-referrer",
          mode: "cors",
          integrity: source.integrity,
          cache,
          signal,
        });
        if (!request.integrity) throw Error("Missing integrity support");
        const response = await fetch(request);
        if (!response.ok) throw Error("Runtime unavailable");
        // Fetch rejects a body with an invalid Subresource Integrity digest.
        const blob = await response.blob();
        if (blob.size !== source.bytes) throw Error("Wrong file size");
        return [name, blob];
      }),
    );
    if (signal.aborted) return;
    // Reinstate the offline policy before creating the Blob worker. Reuse the
    // verified, immutable Blobs for subsequent fresh workers, even without a cache.
    const policy = document.createElement("meta");
    policy.httpEquiv = "Content-Security-Policy";
    policy.content = "connect-src 'none'";
    document.head.append(policy);
    Object.assign(bundle.assets, Object.fromEntries(files));
    needsRuntime = false;
  } catch {
    throw Error(
      t(
        "Couldn’t load or verify Python from jsDelivr. Reconnect and run again, or use an offline build.",
        "无法从 jsDelivr 加载或校验 Python。请联网后重试，或使用离线版。",
      ),
    );
  }
}
