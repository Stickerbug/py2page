function quote(text) {
  if (/^[a-zA-Z0-9_.\/:+-]+$/.test(text)) return text;
  if ($("shell").value === "ps") return "'" + text.replace(/['‘’‚‛]/g, (c) => c + c) + "'";
  const replacement = "'\\''";
  return "'" + text.replaceAll("'", replacement) + "'";
}
function omitUrl(part, box) {
  return (
    part.url &&
    !box.querySelector("input").value.trim() &&
    enabledParts().some((p) => options.get(p.flag).standalone)
  );
}
function tokens() {
  const out = [...spec.program];
  let cluster;
  for (const part of task().parts) {
    if ("literal" in part) {
      out.push(part.literal);
      continue;
    }
    if (!part.flag) {
      if (omitUrl(part, controls.get(part))) continue;
      out.push(
        controls.get(part).querySelector("input").value || (part.url ? "VIDEO_URL" : "VALUE"),
      );
      continue;
    }
    const opt = options.get(part.flag);
    if (!part.on || !enabled(opt)) continue;
    const values = part.values.map((v) => (opt.sensitive ? "REDACTED" : v || "VALUE"));
    const spelling = part.join != null ? part.spelling + part.join + values.shift() : part.spelling;
    if (part.cluster && cluster === part.cluster) out[out.length - 1] += spelling.slice(1);
    else out.push(spelling);
    cluster = part.cluster;
    out.push(...values);
  }
  return out;
}
function validateCommand() {
  for (const [p, box] of controls) {
    if (p.flag) {
      if (!p.on || !enabled(options.get(p.flag))) continue;
      if (!options.get(p.flag).sensitive && p.values.some((v) => !v))
        return t("Enter a value for ", "请填写参数 ") + p.flag;
    } else if (omitUrl(p, box)) continue;
    else if (p.url && !/^https?:\/\/[^\s]+$/i.test(box.querySelector("input").value.trim()))
      return t("Enter a full video URL.", "请输入完整的视频链接。");
    else if (!box.querySelector("input").value.trim())
      return p.url
        ? t("Enter a video URL.", "请输入视频链接。")
        : t("Complete the input fields.", "请填写输入项。");
  }
  return "";
}
function blocked() {
  if (!native) return "";
  for (const p of enabledParts()) {
    const o = options.get(p.flag);
    if (
      !o.native ||
      (o.pattern && !new RegExp("^(?:" + o.pattern + ")$").test(p.values[0])) ||
      (o.suggestions && !o.pattern && !o.suggestions.includes(p.values[0]))
    )
      return (
        p.flag +
        t(" or its current value is available for copying only.", " 或当前取值仅支持复制命令。")
      );
    if (!spec.ffmpeg && (o.ffmpeg || (p.flag === "--format" && p.values[0] !== "best")))
      return t(
        "Install FFmpeg and ffprobe, or choose Best single file.",
        "需要 FFmpeg 和 ffprobe，或选择单文件画质。",
      );
  }
  if (new Set(enabledParts().map((p) => p.flag)).size !== enabledParts().length)
    return t("Repeated options are available for copying only.", "重复选项仅支持复制命令。");
  return "";
}
function sync() {
  for (const [p, box] of controls) {
    if (!p.flag) continue;
    const off = !enabled(options.get(p.flag));
    box.classList.toggle("inactive", off);
    for (const field of box.querySelectorAll("input,select")) field.disabled = off;
  }
  alertText();
  $("outcome").hidden = true;
  const argv = tokens();
  $("argv").replaceChildren();
  argv.forEach((v, i) => {
    if (i) $("argv").append(" ");
    if (i === 0 && $("shell").value === "ps" && quote(v) !== v) $("argv").append("& ");
    $("argv").append(v.startsWith("-") ? el("b", null, quote(v)) : quote(v));
  });
  const problem = blocked();
  $("start").disabled = !!problem || busy || sessionEnded;
  const secret = enabledParts().some((p) => options.get(p.flag).sensitive);
  let note = secret
    ? t(
        "Sensitive values are replaced with REDACTED when copied.",
        "敏感值在复制时会替换为 REDACTED。",
      )
    : problem;
  if (native && !note) {
    note = t("Only download media you have permission to use.", "请仅下载有权使用的内容。");
    if (!spec.javascript)
      note +=
        " " +
        t(
          "No Deno or Node found. Some videos may fail.",
          "未检测到 Deno 或 Node，部分视频可能无法处理。",
        );
  }
  if (!native && !note && spec.video)
    note = t(
      "Requires yt-dlp. Merging and audio conversion also need FFmpeg.",
      "运行需安装 yt-dlp，合并与转码还需要 FFmpeg。",
    );
  if (!native && enabledParts().some((p) => p.flag === "--exec"))
    note = t("Review any external commands before execution.", "请在运行前核对所有外部命令。");
  $("hint").textContent = note;
  setLabel("copy", "copy", copyLabel);
}
let restoreCopy;
async function copyCommand() {
  const error = validateCommand();
  if (error) {
    alertText(error);
    return;
  }
  const text = $("argv").textContent;
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const area = el("textarea", "sr");
    area.value = text;
    document.body.append(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    if (!ok) {
      alertText(t("Select the command and copy it manually.", "请选中命令手动复制。"));
      return;
    }
  }
  alertText();
  setLabel("copy", "check", t("Copied", "已复制"));
  clearTimeout(restoreCopy);
  restoreCopy = setTimeout(() => setLabel("copy", "copy", copyLabel), 1800);
}
initialize();
