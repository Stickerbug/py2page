// This file is embedded only in the sandboxed drawing frame. Never insert
// returned markup into the application DOM or enable Mermaid callbacks.
"use strict";
function staticSvg(source) {
  const doc = new DOMParser().parseFromString(source, "image/svg+xml");
  const root = doc.documentElement;
  if (
    root.localName !== "svg" ||
    root.namespaceURI !== "http://www.w3.org/2000/svg" ||
    doc.doctype ||
    doc.querySelector("parsererror")
  )
    throw Error("Renderer returned an invalid SVG");
  const external =
    /@import|(?:https?:|data:|javascript:|vbscript:|file:|\/\/)|url\s*\(\s*['"]?(?!#)/i;
  for (const node of doc.querySelectorAll("*")) {
    if (
      node.namespaceURI !== root.namespaceURI ||
      /^(?:script|foreignObject|iframe|image|audio|video|animate.*|set|discard|feImage|object|embed)$/i.test(
        node.localName,
      )
    )
      throw Error(
        "Use a diagram with plain text labels and no embedded media.",
      );
    if (
      node.localName === "style" &&
      (external.test(node.textContent) || node.textContent.includes("\\"))
    )
      throw Error("External diagram styles are unavailable");
    for (const attribute of [...node.attributes]) {
      const key = attribute.localName.toLowerCase(),
        value = attribute.value;
      if (
        key.startsWith("on") ||
        key === "src" ||
        key === "base" ||
        (key === "href" && !/^#[\w.-]+$/.test(value))
      )
        node.removeAttributeNode(attribute);
      else if (
        (key === "style" || /url\s*\(/i.test(value)) &&
        (external.test(value) || value.includes("\\"))
      )
        throw Error("External diagram references are unavailable");
    }
  }
  return new XMLSerializer().serializeToString(root);
}
async function draw({ module, theme, input }) {
  const url = URL.createObjectURL(module);
  try {
    await new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.onload = resolve;
      script.onerror = () =>
        reject(Error("Cannot load bundled diagram renderer"));
      script.src = url;
      document.head.append(script);
    });
    globalThis.mermaid.initialize({
      startOnLoad: false,
      theme,
      securityLevel: "strict",
      htmlLabels: false,
      flowchart: { htmlLabels: false },
      maxEdges: 500,
      maxTextSize: 24000,
      fontFamily: "Arial, sans-serif",
      suppressErrorRendering: true,
    });
    const { svg } = await globalThis.mermaid.render("diagram", input);
    return staticSvg(svg);
  } finally {
    URL.revokeObjectURL(url);
  }
}
window.addEventListener(
  "message",
  async ({ ports, data, source }) => {
    if (source !== parent || !ports[0]) return;
    try {
      ports[0].postMessage({ svg: await draw(data) });
    } catch (err) {
      ports[0].postMessage({
        error: String(err.message || err).slice(0, 1000),
      });
    } finally {
      ports[0].close();
    }
  },
  { once: true },
);
