// Shared by the media worker and the optional direct-to-disk action.
// Capture Fetch before the worker installs Pyodide's in-memory loader.
const mediaAccess = "__MEDIA_ACCESS__";
const mediaOrigin = "__MEDIA_ORIGIN__" || self.origin;
const mediaFetch = self.fetch.bind(self);
const mediaLimit = 512 * 1024 * 1024;
function mediaError(code) {
  throw Error("media:" + code);
}

function mediaAddress(raw) {
  let u;
  try {
    u = new URL(raw);
  } catch {
    mediaError("origin");
  }
  const host = u.hostname.replace(/\.$/, "");
  if (
    u.protocol !== "https:" ||
    u.port ||
    u.username ||
    u.password ||
    host.includes(":") ||
    !host.includes(".") ||
    /(^|\.)(localhost|local|internal|home|lan|\d+)$/.test(host)
  )
    mediaError("origin");
  if (/\.(m3u8|mpd)$/i.test(u.pathname)) mediaError("stream");
  u.hash = "";
  return u;
}

// Both the UI and the worker check the pinned origin independently.
function mediaSource(raw) {
  if (mediaAccess === "offline") mediaError("origin");
  if (mediaAccess === "session" || mediaAccess === "extension") {
    if (mediaAccess === "session" && !self.origin.startsWith("https://")) mediaError("site");
    if (raw.startsWith("/")) raw = new URL(raw, mediaOrigin).href;
    const u = mediaAddress(raw);
    if (u.origin !== mediaOrigin) mediaError("site");
    return u;
  }
  return mediaAddress(raw);
}

// Only pass a single public video ID to the watch page. Drop tracking, playlist
// and playback parameters. Never forward extra query parameters from the extractor.
function watchURL(u) {
  const short = u.hostname === "youtu.be";
  if (!short && !/^(www\.|m\.)?youtube\.com$/.test(u.hostname)) return null;
  const id = short
    ? u.pathname.slice(1)
    : u.pathname === "/watch"
      ? u.searchParams.get("v")
      : u.pathname.match(/^\/(?:shorts|embed)\/([\w-]{11})\/?$/)?.[1];
  if (!id || !/^[\w-]{11}$/.test(id)) mediaError("watch");
  return "https://www.youtube.com/watch?v=" + id;
}

function mediaType(res, href) {
  const type = (res.headers.get("content-type") || "").split(";")[0].trim().toLowerCase();
  if (!type || type === "application/octet-stream") {
    const match = new URL(href).pathname.match(/\.(mp4|webm)$/i);
    if (match) return "video/" + match[1].toLowerCase();
  }
  return type;
}

function mediaReader(onProgress, { signal, limit = mediaLimit, session = false } = {}) {
  const hosted = mediaAccess === "session";
  if (session && !hosted) mediaError("site");
  const cross = hosted && mediaOrigin !== self.origin;
  let count = 0,
    received = 0;
  async function open(href, retry = true) {
    if (++count > 8) mediaError("requests");
    onProgress({ phase: "fetching" });
    const target = mediaSource(href);
    const res = await mediaFetch(target.href, {
      method: "GET",
      mode: hosted && !cross ? "same-origin" : "cors",
      // A non-safelisted header requires the remote server to opt in before
      // the browser can issue a credentialed GET. The header holds no secret.
      headers: cross && session ? { "X-Media-Session": "1" } : {},
      credentials: session ? (cross ? "include" : "same-origin") : "omit",
      redirect: "error",
      referrerPolicy: "no-referrer",
      cache: "no-store",
      signal,
    }).catch(() => mediaError("network"));
    if (res.status !== 200 || !res.body) {
      await res.body?.cancel().catch(() => {});
      const seconds = Number(res.headers.get("retry-after") ?? 1);
      if (
        retry &&
        count < 8 &&
        [502, 503, 504].includes(res.status) &&
        seconds >= 0 &&
        seconds <= 5
      ) {
        onProgress({ phase: "retrying" });
        await new Promise((resolve) => setTimeout(resolve, Math.max(1, seconds) * 1000));
        signal?.throwIfAborted();
        return open(href, false);
      }
      mediaError("HTTP " + res.status);
    }
    const type = mediaType(res, href);
    const video = type === "video/mp4" || type === "video/webm";
    const max = video ? limit : 2 * 1024 * 1024;
    const size = Number(res.headers.get("content-length")) || 0;
    if (size > max || received + size > limit) {
      await res.body.cancel().catch(() => {});
      mediaError(video ? "limit" : "pageLimit");
    }
    let total = 0,
      last = 0;
    const stream = res.body.pipeThrough(
      new TransformStream({
        transform(chunk, controller) {
          received += chunk.length;
          total += chunk.length;
          if (total > max || received > limit) mediaError(video ? "limit" : "pageLimit");
          if (performance.now() - last > 120 || total === size) {
            onProgress({ phase: "fetching", bytes: total, size });
            last = performance.now();
          }
          controller.enqueue(chunk);
        },
        flush() {
          if (!total) mediaError("empty");
        },
      }),
    );
    return { stream, type, video };
  }
  return open;
}
