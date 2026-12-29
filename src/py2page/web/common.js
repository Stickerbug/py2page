"use strict";
const $ = (id) => document.getElementById(id);
const paths = {
  moon: "M20.5 13.5A9 9 0 0 1 10.5 3a9 9 0 1 0 10 10.5Z",
  sun: "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
  sliders:
    "M3 7h4m5 0h9M3 17h9m5 0h4M12 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Zm5 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Z",
  eye: "M2 12q10-16 20 0-10 16-20 0ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
  reset: "M3 11a9 9 0 1 1 2.5 7M3 4v7h7",
  right: "M4 12h16m-7-7 7 7-7 7",
  shield: "m12 2 8.5 3v6c0 5-3 8.5-8.5 11-5.5-2.5-8.5-6-8.5-11V5ZM8.5 11.8l2.5 2.5 4.8-5",
  later: "M21 3v6h-6M21 9a9 9 0 1 0 .1 6M12 7v5l3 2",
  earlier: "M3 3v6h6M3 9a9 9 0 1 1-.1 6M12 7v5l-3 2",
  math: "M19 7V4H5l8 8-8 8h14v-3",
  grid: "M3 4h18v16H3zM3 10h18M3 15h18M10 10v10",
  filter: "M3 4h18l-7 9v6l-4 2v-8L3 4Z",
  sort: "M3 6h11M3 11h8M3 16h5M17 5v15m-4-4 4 4 4-4",
  chart: "M4 20V12h3v8zM11 20V4h3v16zM18 20V8h3v12z",
  plus: "M5 12h14M12 5v14",
  minus: "M5 12h14",
  down: "m6 9 6 6 6-6",
  copy: "M10 9h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2ZM15 6V4a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h1",
  expand: "M9 3H3v6m12-6h6v6M3 15v6h6m12-6v6h-6",
  shrink: "M3 9h6V3m6 0v6h6M3 15h6v6m6 0v-6h6",
  upload: "M4 15v4a1.5 1.5 0 0 0 1.5 1.5h13A1.5 1.5 0 0 0 20 19v-4M12 15V3M7 8l5-5 5 5",
  swap: "M4 8h16l-4-4M20 16H4l4 4",
  download: "M3 15v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4M12 3v12m-5-5 5 5 5-5",
  terminal: "m4 5 7 7-7 7m9-1h7",
  info: "M22 12A10 10 0 1 1 2 12a10 10 0 1 1 20 0ZM12 16v-5m0-3v-.2",
  file: "M5 2h9l5 5v15H5zM14 2v6h5m-10 5h6m-6 4h5",
  check: "m5 12 4.5 4.5L19 7",
  close: "M6 6l12 12M6 18 18 6",
  success: "M22 12A10 10 0 1 1 2 12a10 10 0 1 1 20 0ZM8 12l3 3 5-6",
  stop: "M5 5h14v14H5z",
  code: "m7 7-5 5 5 5m10-10 5 5-5 5m-4-14-4 18",
  zip: "M5 2h9l5 5v15H5zM10 2v2h2V2m-2 5h2V6h-2zm0 3h2v1h-2zm0 4h2v4h-2z",
  folder: "M3 5h7l2 3h9v12H3zM8 14h8",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6",
};

function el(tag, cls, text) {
  const item = document.createElement(tag);
  if (cls) item.className = cls;
  if (text != null) item.textContent = text;
  return item;
}
function icon(name, size = 18) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const path = document.createElementNS(ns, "path");
  const attrs = {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    stroke: "currentColor",
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
    fill: "none",
    "stroke-width": 1.8,
    "aria-hidden": "true",
  };
  for (const [k, v] of Object.entries(attrs)) svg.setAttribute(k, v);
  path.setAttribute("d", paths[name]);
  svg.append(path);
  return svg;
}
function tooltip(button, name, description) {
  button.replaceChildren(icon(name));
  button.title = description;
  button.setAttribute("aria-label", description);
  return button;
}
function button(text, action, cls) {
  const btn = el("button", cls, text);
  btn.type = "button";
  btn.onclick = action;
  return btn;
}
let isDark = matchMedia("(prefers-color-scheme:dark)").matches;

function theme() {
  document.documentElement.classList.toggle("dark", isDark);
  tooltip(
    $("theme"),
    isDark ? "sun" : "moon",
    isDark ? t("Light theme", "浅色模式") : t("Dark theme", "深色模式"),
  );
}
