// Shared shell for stateful repositories and declarative API operations.
const payload = JSON.parse($("payload").textContent);
const spec = payload.spec;
const t = (en, zh) => (spec.language === "zh" ? zh : en);
const main = $("client");
const dialog = $("modal");
const message = el("p", "client-feedback");
message.setAttribute("role", "status");
message.hidden = true;
Object.assign(paths, {
  branch:
    "M6 3v12m3 3a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM21 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM18 9c0 6-9 3-12 6",
  commit: "M2 12h5m10 0h5M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0Z",
  sync: "M3 10a9 9 0 0 1 15-5l3 3m0-5v5h-5M21 14a9 9 0 0 1-15 5l-3-3m0 5v-5h5",
  history: "M4 5v5h5M4 10a8 8 0 1 1 1 7m7-9v5l3 2",
  edit: "M13 6l5 5M4 15 16 3a2 2 0 0 1 3 0l2 2a2 2 0 0 1 0 3L9 20l-6 1z",
  trash: "M3 6h18M6 6l1 15h10l1-15M9 6V3h6v3M10 10v7m4-7v7",
  repo: "M4 18V5a2 2 0 0 1 2-2h13v18H6a2 2 0 1 1 0-4h13M9 7h6",
  cloud: "M6 18a5 5 0 1 1 0-10 6 6 0 0 1 12 1 4.5 4.5 0 1 1 0 9Z",
});
function box(cls, ...children) {
  const d = el("div", cls);
  d.append(...children);
  return d;
}
function act(id, text, handler, cls = "tool-btn", symbol = "") {
  const btn = button(text, handler, cls);
  if (id) btn.id = id;
  if (symbol) btn.prepend(icon(symbol, 16));
  return btn;
}
function input(id, value = "", type = "text") {
  const field = el(type === "textarea" ? "textarea" : "input");
  if (type !== "textarea") field.type = type;
  field.autocomplete = "off";
  field.id = id;
  field.value = value;
  field.spellcheck = false;
  return field;
}
function selectInput(id, options, value) {
  const node = el("select");
  node.id = id;
  for (const item of options)
    node.add(Array.isArray(item) ? new Option(item[1], item[0]) : new Option(item, item));
  node.value = value;
  return node;
}
function labeled(label, node) {
  const group = el("label", "client-label");
  group.append(el("span", null, label), node);
  return group;
}
function feedback(text = "", error = false) {
  message.hidden = !text;
  message.textContent = text;
  message.classList.toggle("problem", error);
}
function download(name, data, type = "application/zip") {
  const link = el("a");
  link.download = name;
  link.href = URL.createObjectURL(new Blob([data], { type }));
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}
function modal(title, ...nodes) {
  const close = act("", t("Close", "关闭"), () => dialog.close(), "icon");
  tooltip(close, "close", t("Close", "关闭"));
  dialog.replaceChildren(box("row", el("h2", null, title), close), ...nodes);
  if (!dialog.open) dialog.showModal();
}
function ask(title, details, label, action) {
  modal(
    title,
    el("p", "client-summary", details),
    box(
      "client-end",
      act("cancel-confirm", t("Cancel", "取消"), () => dialog.close()),
      act(
        "confirm",
        label,
        () => {
          dialog.close();
          action();
        },
        "tool-btn solid",
      ),
    ),
  );
}
function header(...items) {
  const heading = el("h1", null, spec.title);
  const line = box("client-heading", box("client-tools", heading, ...items));
  if (spec.description) line.append(el("p", "muted", spec.description));
  return line;
}
function credits(label) {
  const btn = act(
    "about",
    label,
    () => {
      const items = Object.entries(payload.notices).map(([title, body]) => {
        const d = el("details");
        d.append(el("summary", null, title), el("pre", null, body));
        return d;
      });
      modal(t("Components and licenses", "组件与许可"), ...items);
    },
    "quiet",
    "info",
  );
  return box("client-credits", btn);
}
function sizeText(n) {
  return n < 1024
    ? n + " B"
    : n < 1048576
      ? (n / 1024).toFixed(1) + " KiB"
      : (n / 1048576).toFixed(1) + " MiB";
}
document.documentElement.lang = spec.language;
document.title = spec.title;
$("brand").textContent = spec.brand;
document
  .querySelector(".privacy")
  .replaceChildren(
    icon(spec.origin ? "cloud" : "shield", 16),
    spec.origin ? new URL(spec.origin).host : t("Runs locally", "本地运行"),
  );
$("theme").onclick = () => {
  isDark = !isDark;
  theme();
};
theme();
const tip = (text) => el("p", "client-hint", text);
