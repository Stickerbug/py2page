// No page scripts, annotations, form controls, system fonts or remote resources.
// Parse and rasterize in a disposable worker. Only the pinned modules become code.
"use strict";
let doc, pdf;

async function unpackModule(base64) {
  const bytes = Uint8Array.fromBase64
    ? Uint8Array.fromBase64(base64)
    : Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  const body = await new Response(stream).arrayBuffer();
  const url = URL.createObjectURL(new Blob([body], { type: "text/javascript" }));
  try {
    return await import(url);
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function openDocument({ modules, bytes }) {
  // Use PDF.js's in-process transport. We are already off the UI thread.
  // The display module needs only a canvas factory, never a real document.
  self.window = self;
  self.pdfjsWorker = await unpackModule(modules[1]);
  pdf = await unpackModule(modules[0]);
  const ownerDocument = {
    createElement(tag) {
      if (tag === "canvas") return new OffscreenCanvas(1, 1);
      throw Error("Unsupported PDF element");
    },
  };
  const data = bytes instanceof Blob ? new Uint8Array(await bytes.arrayBuffer()) : bytes;
  const task = pdf.getDocument({
    data,
    ownerDocument,
    disableWorkerRendering: true,
    useSystemFonts: false,
    disableFontFace: true,
    isEvalSupported: false,
    enableXfa: false,
    useWasm: false,
    disableRange: true,
    disableStream: true,
    disableAutoFetch: true,
    useWorkerFetch: false,
    maxImageSize: 16 * 1024 * 1024,
    canvasMaxAreaInBytes: 32 << 20,
    stopAtErrors: true,
    verbosity: 0,
  });
  task.onPassword = () => {
    self.postMessage({ error: "password" });
    task.destroy();
  };
  return task.promise;
}

self.onmessage = async ({ data }) => {
  try {
    if (!doc) doc = await openDocument(data);
    const page = await doc.getPage(data.page);
    const base = page.getViewport({ scale: 1 });
    const longest = Math.max(base.width, base.height);
    if (!(longest > 0 && Number.isFinite(longest))) throw Error("Bad PDF dimensions");
    const viewport = page.getViewport({ scale: Math.min(4, 1920 / longest) });
    const canvas = new OffscreenCanvas(Math.ceil(viewport.width), Math.ceil(viewport.height));
    await page.render({
      viewport,
      canvasContext: canvas.getContext("2d"),
      annotationMode: pdf.AnnotationMode.DISABLE,
    }).promise;
    const bitmap = canvas.transferToImageBitmap();
    page.cleanup();
    self.postMessage({ bitmap, page: data.page, total: doc.numPages }, [bitmap]);
  } catch {
    self.postMessage({ error: "invalid" });
  }
};
