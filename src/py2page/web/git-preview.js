function gitPreview(file, note) {
  const diff = spec.entry.operation === "diff";
  if (diff && !file.bytes.length) {
    center(
      "check",
      t("No differences", "没有差异"),
      t("The selected lines match.", "按当前比较规则，两份文件一致。"),
    );
    return;
  }
  const text = decoder.decode(file.bytes.subarray(0, 64000));
  const lines = text.split(/\r?\n/, 502);
  const partial = file.bytes.length > 64000 || lines.length > 501;
  if (partial) note.push(t("Partial preview", "部分预览"));
  if (!diff && currentResult.count)
    note.push(
      spec.language === "zh"
        ? currentResult.count + " 处冲突"
        : "Conflicts · " + currentResult.count,
    );
  $("raw").hidden = $("copy").hidden = false;
  $("raw").setAttribute("aria-pressed", String(raw));
  const view = el("div", "patch" + (diff ? "" : " merged"));
  const marker = spec.fields.find((f) => f.key === "--marker-size");
  const markerSize = Number(controls.get(marker)?.value || 7);
  let left,
    right,
    added = 0,
    removed = 0,
    side = "";
  for (const [index, line] of lines.slice(0, 501).entries()) {
    if (!line && index === lines.length - 1) break;
    let a = "",
      b = "",
      tone = "";
    if (diff) {
      if (index < 4) continue;
      const hunk = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)/);
      if (hunk) {
        left = Number(hunk[1]);
        right = Number(hunk[2]);
        tone = "hunk";
      } else if (!line.startsWith("\\")) {
        if (!line.startsWith("+")) a = left++;
        if (!line.startsWith("-")) b = right++;
        if (a === "") {
          tone = "insert";
          added++;
        }
        if (b === "") {
          tone = "remove";
          removed++;
        }
      }
    } else {
      a = index + 1;
      if (
        currentResult.count &&
        /^[<=>|]/.test(line) &&
        line.startsWith(line[0].repeat(markerSize)) &&
        (line.length === markerSize || line[markerSize] === " ")
      ) {
        side = { "<": "insert", "|": "", "=": "remove", ">": "" }[line[0]];
        tone = "hunk";
      } else tone = side;
    }
    const row = el("div", tone);
    row.append(el("span", null, String(a)));
    if (diff) row.append(el("span", null, String(b)));
    row.append(el("code", null, line || " "));
    view.append(row);
  }
  if (diff && !partial) note.push("+" + added + "  −" + removed);
  $("canvas").replaceChildren(raw ? codePreview(text) : view);
}
