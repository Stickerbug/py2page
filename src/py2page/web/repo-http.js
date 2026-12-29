// Smart HTTP is limited to the chosen repository. No page cookies, redirects,
// public proxy or access to the user's Git configuration.
async function limitedBody(response) {
  const chunks = [];
  let total = 0;
  const reader = response.body?.getReader();
  if (reader)
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      if ((total += value.length) > maxBytes) {
        await reader.cancel();
        fail("Git transfer exceeds 32 MiB");
      }
      chunks.push(value);
    }
  return chunks;
}
function smartHTTP(origin, repo, token, signal) {
  if (!/^[-\w.]+\/[-\w.]+$/.test(repo) || repo.split("/").some((x) => x === "." || x === ".."))
    fail("Use owner/repository");
  const url = origin + "/" + repo.replace(/\.git$/, "") + ".git";
  const http = {
    async request(req) {
      const suffix = req.url.slice(url.length);
      const discovery =
        req.method === "GET" && /^\/info\/refs\?service=git-(upload|receive)-pack$/.test(suffix);
      const transfer = req.method === "POST" && /^\/git-(upload|receive)-pack$/.test(suffix);
      if (!req.url.startsWith(url) || !(discovery || transfer)) fail("Unexpected Git endpoint");
      const headers = new Headers();
      for (const [key, val] of Object.entries(req.headers || {}))
        if (/^(?:accept|content-type|git-protocol)$/i.test(key)) headers.set(key, val);
      if (token) headers.set("Authorization", "Basic " + btoa("x-access-token:" + token));
      const parts = [];
      if (req.body) for await (const chunk of req.body) parts.push(chunk);
      const body = req.body ? new Blob(parts) : undefined;
      if (body?.size > maxBytes) fail("Git request too large");
      const response = await fetch(req.url, {
        method: req.method,
        headers,
        body,
        signal,
        credentials: "omit",
        redirect: "error",
        referrerPolicy: "no-referrer",
        cache: "no-store",
      });
      if (!response.ok) fail("Git HTTP " + response.status);
      const chunks = await limitedBody(response);
      return {
        url: req.url,
        method: req.method,
        statusCode: response.status,
        statusMessage: response.statusText,
        headers: Object.fromEntries(response.headers),
        body: (async function* () {
          yield* chunks;
        })(),
      };
    },
  };
  return { url, http };
}
