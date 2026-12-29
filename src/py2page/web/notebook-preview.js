"use strict";
// Never evaluate cells, render rich HTML, follow links, or load notebook assets.
function notebookView(text) {
  let book;
  try {
    book = JSON.parse(text);
  } catch {
    return null;
  }
  if (book?.nbformat !== 4 || !Array.isArray(book.cells)) return null;
  const root = el("div", "notebook");
  const count = book.cells.length;
  const cells = book.cells.slice(0, 32);
  let outputCount = 0;
  let partial = count !== cells.length;
  const source = (value) =>
    typeof value === "string"
      ? value
      : Array.isArray(value) && value.every((item) => typeof item === "string")
        ? value.join("")
        : null;
  function clip(value) {
    if (value.length <= 3000) return value;
    partial = true;
    return value.slice(0, 3000) + "…";
  }
  for (const cell of cells) {
    const code = cell?.cell_type === "code";
    const value = source(cell?.source);
    if (value === null || (!code && !["markdown", "raw"].includes(cell.cell_type))) return null;
    const section = el("section");
    if (code) {
      const number = Number.isSafeInteger(cell.execution_count) ? cell.execution_count : " ";
      const row = el("div", "cell-code");
      row.append(el("span", "cell-count", "[" + number + "]"), el("pre", null, clip(value)));
      section.append(row);
      if (!Array.isArray(cell.outputs)) return null;
      outputCount += cell.outputs.length;
      if (cell.outputs.length > 4) partial = true;
      for (const item of cell.outputs.slice(0, 4)) {
        const plain = source(item?.text ?? item?.data?.["text/plain"] ?? item?.evalue);
        if (plain === null) partial = true;
        section.append(
          el(
            "pre",
            "cell-result",
            plain === null ? t("Rich output omitted", "已省略富媒体输出") : clip(plain).trimEnd(),
          ),
        );
      }
    } else {
      const heading = cell.cell_type === "markdown" && value.match(/^#{1,6}\s+([^\r\n]+)\s*$/);
      section.append(el(heading ? "h3" : "p", null, clip(heading ? heading[1] : value)));
    }
    root.append(section);
  }
  const info = el("div", "book-info");
  info.append(el("span", null, t(count + (count === 1 ? " cell" : " cells"), count + " 个单元格")));
  if (count === cells.length) {
    info.append(
      el(
        "span",
        null,
        t(outputCount + (outputCount === 1 ? " output" : " outputs"), outputCount + " 个输出"),
      ),
    );
  }
  if (partial) info.append(el("span", null, t("Partial preview", "部分预览")));
  root.prepend(info);
  return root;
}
