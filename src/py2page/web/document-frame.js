// Layout engines run in their own opaque, short-lived document. Only the
// trusted renderer source enters the HTML. Input travels as structured data.
function renderDocument(worker, task, port) {
  if (worker.frameCleanup || spec.engine?.abi !== "dom" || !bundle.renderer) {
    port.postMessage({ error: "Unexpected document request" });
    return;
  }
  const frame = document.createElement("iframe");
  frame.setAttribute("sandbox", "allow-scripts");
  frame.setAttribute("inert", "");
  frame.setAttribute("aria-hidden", "true");
  frame.referrerPolicy = "no-referrer";
  frame.style.cssText =
    "position:fixed;left:-12000px;top:0;visibility:hidden;border:0;height:800px";
  frame.width = String(task.width);
  const nonce = crypto.randomUUID().replaceAll("-", "");
  const html =
    "<!doctype html><meta charset=utf-8>" +
    '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; ' +
    "script-src 'nonce-" +
    nonce +
    "' blob:; style-src 'unsafe-inline'; img-src data:; font-src data:; " +
    "base-uri 'none'; form-action 'none'; connect-src 'none'; worker-src 'none'; frame-src 'none'" +
    '"><body><script nonce="' +
    nonce +
    '">' +
    bundle.renderer +
    "<\/script>";
  const url = URL.createObjectURL(new Blob([html], { type: "text/html" }));
  worker.frameCleanup = () => {
    URL.revokeObjectURL(url);
    frame.remove();
    port.close();
  };
  frame.addEventListener(
    "load",
    () => {
      if (frame.isConnected) frame.contentWindow.postMessage(task, "*", [port]);
    },
    { once: true },
  );
  frame.src = url;
  document.body.append(frame);
}
