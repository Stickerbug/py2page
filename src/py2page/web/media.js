// Source choice is shared by the four ordinary task tabs. Link mode is opt-in at build time.
Object.assign(paths, {
  video: "M3 5h12v14H3zM15 10l6-4v12l-6-4",
  audio: "M3 10v4M7 6v12M12 3v18M17 5v14M21 10v4",
  captions: "M3 5h18v14H3zM6 11h4m3 0h5M6 15h7m3 0h2",
  external: "M14 4h6v6m0-6L10 14m0-9H5a1 1 0 0 0-1 1v13a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1v-5",
  link: "M9 15l6-6M7 11l-3 3a5 5 0 0 0 7 7l3-3M17 13l3-3a5 5 0 0 0-7-7l-3 3",
});
labels.command = t("Processing log", "处理日志");
$("inspect").hidden = true;
const clips = {};
for (const [name, data] of Object.entries(bundle.clips)) {
  clips["/" + name] = {
    name,
    type: name.endsWith(".vtt") ? "text/vtt" : "video/webm",
    bytes: decode(data),
  };
}
delete bundle.clips;
const markup =
  "<title>Sunset bay</title><video>" +
  [360, 720]
    .map(
      (h) =>
        '<source src="/bay-' +
        h +
        '.webm" height="' +
        h +
        '" width="' +
        (h * 16) / 9 +
        '" type="video/webm">',
    )
    .join("") +
  ["zh-Hans", "en"]
    .map((lang) => '<track src="/bay.' + lang + '.vtt" kind="subtitles" srclang="' + lang + '">')
    .join("") +
  "</video>";
clips["/index.html"] = { type: "text/html", bytes: encoder.encode("<!doctype html>" + markup) };
let mediaMode = "sample",
  mediaURL = "",
  mediaFile = null;
const fileSource = {
  kind: "file",
  key: "source",
  label: t("Local video", "本地视频"),
  accept: ".mp4,.webm",
  validate(file) {
    if (isSaved(file) && file.size > 8 * 1024 * 1024) throw Error(mediaMessage("saved"));
  },
};
const isSaved = (file) => file && ["html", "htm", "json"].includes(ext(file.name));
const sourcePanel = el("div", "source-panel");
$("fields").before(sourcePanel);

// A session choice lasts for a single explicit action, including its page
// and selected file requests. No cookie values are passed to the worker.
const mediaHost = spec.media.origin ? new URL(spec.media.origin).host : "";
const siteReady = self.isSecureContext && self.origin.startsWith("https://") && self.top === self;
function takeMediaSession() {
  const check = $("use-session");
  if (!spec.media.session || !siteReady || !check?.checked) return false;
  check.checked = false;
  return true;
}
function mediaControls(restore) {
  if (!restore) {
    releaseMediaFolder();
    mediaMode = spec.media.links && !spec.media.session ? "link" : "sample";
    mediaURL = spec.media.downloadURL || "";
    mediaFile = null;
  }
  if (mediaMode !== "sample") discardStandby();
  labels.run =
    mediaMode === "link" && spec.entry.target === "video" && !spec.media.session
      ? t("Preview & process", "预览与处理")
      : tasks[activeTask].action;
  const local = mediaMode === "local",
    remote = mediaMode === "link";
  const group = el("div", "sources");
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", t("Media source", "视频来源"));
  const modes = [
    ["sample", "video", t("Sample", "样片")],
    ["local", "folder", t("Local file", "本地文件")],
  ];
  if (spec.media.links && (!spec.media.session || siteReady))
    modes.push([
      "link",
      "link",
      mediaHost
        ? t("Media site", "媒体站")
        : spec.media.session
          ? t("This site", "本站")
          : t("Link", "链接"),
    ]);
  for (const [key, glyph, label] of modes) {
    const pick = button(label, () => {
      if (key === mediaMode) return;
      if (mediaMode === "local") mediaFile = files.get(fileSource);
      mediaMode = key;
      mediaControls(true);
      dirty();
      if (key === "link") $("mediaURL").focus();
    });
    pick.prepend(icon(glyph, 16));
    pick.dataset.source = key;
    pick.setAttribute("aria-pressed", String(key === mediaMode));
    group.append(pick);
  }
  sourcePanel.replaceChildren(group);
  if (spec.media.session && !siteReady)
    sourcePanel.append(
      el(
        "small",
        "muted",
        t(
          "Open this tool on its HTTPS site for signed-in links.",
          "在本站的 HTTPS 页面打开此工具，才能使用登录状态。",
        ),
      ),
    );
  files.delete(fileSource);
  controls.delete(fileSource);
  if (local) {
    const wrap = el("div", "field");
    wrap.append(el("div", "row filelabel"));
    const listing = spec.entry.target === "grid";
    fileSource.hint = listing
      ? t("Video ≤ 512 MiB · HTML / JSON ≤ 8 MiB", "视频 ≤ 512 MiB · 网页 / JSON ≤ 8 MiB")
      : "";
    fileSource.accept = listing ? ".mp4,.webm,.html,.htm,.json" : ".mp4,.webm";
    fileSource.label = listing
      ? t("Video or saved metadata", "视频或本地资料")
      : t("Local video", "本地视频");
    if (!listing && isSaved(mediaFile)) mediaFile = null;
    if (mediaFile) files.set(fileSource, mediaFile);
    addFile(fileSource, wrap);
    sourcePanel.append(wrap);
  } else if (remote) {
    const box = el("div", "field");
    const input = el("input");
    const site = spec.media.session || spec.media.extension;
    input.type = site ? "text" : "url";
    input.inputMode = "url";
    input.id = "mediaURL";
    input.value = mediaURL;
    input.required = true;
    input.autocomplete = "off";
    input.spellcheck = false;
    input.maxLength = 4096;
    input.placeholder = site ? "/media/video.mp4" : "https://example.org/video.mp4";
    const label = el(
      "label",
      null,
      mediaHost
        ? t("Media path or link", "媒体路径或链接")
        : site
          ? t("Link on this site", "本站链接")
          : t("HTTPS link", "HTTPS 链接"),
    );
    label.htmlFor = input.id;
    const head = el("div", "row");
    head.append(label);
    box.append(head, input);
    if (spec.media.extension) {
      hostBadge(box);
    } else if (site) {
      const check = el("input");
      const line = el(
        "label",
        "check",
        t("Use my sign-in for this run", mediaHost ? "本次使用登录状态" : "本次使用本站登录状态"),
      );
      check.id = "use-session";
      check.type = "checkbox";
      check.autocomplete = "off";
      check.onchange = () => dirty();
      check.setAttribute("aria-describedby", "session-note");
      line.prepend(check);
      const note = el(
        "small",
        null,
        t("Only ", "仅访问 ") +
          (mediaHost || location.host) +
          t(". Cookies stay in your browser’s control.", "，由浏览器管理登录状态。"),
      );
      note.id = "session-note";
      box.append(note, line);
    } else {
      head.append(
        button(
          t("Use MDN example", "填入 MDN 示例"),
          () => {
            input.value =
              "https://raw.githubusercontent.com/mdn/interactive-examples/main/live-examples/media/cc0-videos/flower.mp4";
            input.dispatchEvent(new Event("input", { bubbles: true }));
          },
          "quiet",
        ),
      );
      box.append(
        el(
          "small",
          null,
          t(
            "In-app previews are anonymous. Sign in on the website only. Never upload cookies.",
            "页内预览不发送 Cookie。请在原网站登录，无需上传 Cookie 文件。",
          ),
        ),
      );
    }
    input.oninput = () => {
      if (spec.media.session) $("use-session").checked = false;
      mediaURL = input.value;
      dirty();
    };
    sourcePanel.append(box);
    if (spec.media.extension) refreshBadge();
  } else {
    const title = el("div", "clip-title");
    const details = el("div", "meta");
    details.append(
      el("strong", null, t("Sunset bay", "日落海湾")),
      el("span", null, t("6 s · 2 resolutions · 2 subtitle tracks", "6 秒 · 两档画质 · 中英字幕")),
    );
    title.append(icon("video", 22), details);
    sourcePanel.append(title);
  }
  displayBindings(tasks[activeTask].bindings || []);
  const action = spec.entry.target;
  const hints = {
    audio: t(
      "Keep the original audio without re-encoding. AAC saves as M4A, Opus as WebM audio.",
      "保留原始音质。AAC 保存为 M4A，Opus 保存为 WebM 音频。",
    ),
    captions: local
      ? t(
          "For external subtitles, use an HTML5 page or the sample. Embedded captions aren't supported.",
          "本地文件暂不支持内嵌字幕提取。可选择样片或带外挂字幕的 HTML5 网页。",
        )
      : t(
          "Download an existing VTT or SRT track. No speech recognition.",
          "提取现成的 VTT 或 SRT 字幕，不进行语音识别。",
        ),
    grid: local
      ? t(
          "Read a video, a saved YouTube page or a yt-dlp info.json file offline.",
          "可离线查看视频、保存的 YouTube 网页或 yt-dlp 的 info.json。",
        )
      : t(
          "Preview the format list, then download it as JSON.",
          "预览可用格式，再下载为 JSON 文件。",
        ),
    video: local ? t("The original resolution will be preserved.", "本地文件保留原始分辨率。") : "",
  };
  // updateTabs also renders this description after restoring a task's inputs.
  tasks[activeTask].description = hints[action] || "";
  $("task-note").textContent = tasks[activeTask].description;
}
// Report the original options without embedding private example values.
function displayBindings(bindings) {
  const omitted = bindings.filter(
    (b) => !["applied", "overridden", "permission"].includes(b.status),
  );
  if (!omitted.length) return;
  const report = el("details", "bindings");
  const missing = Array.from(new Set(omitted.map((b) => b.spelling)));
  const heading = t("Not applied", "未应用") + " · " + missing.slice(0, 2).join(", ");
  const summary = el(
    "summary",
    null,
    heading + (missing.length > 2 ? " +" + (missing.length - 2) : ""),
  );
  summary.append(icon("down", 16));
  const states = {
    applied: t("Applied", "已应用"),
    permission: t("Choose a folder to apply", "授权文件夹后应用"),
    overridden: t("Replaced by a later option", "后续选项已覆盖"),
    value: t("Unsupported value", "不支持该取值"),
    combination: t("Unavailable for this task", "不适用于当前任务"),
    unavailable: t("Unavailable in the browser", "浏览器无法执行"),
  };
  report.append(summary);
  for (const { flag, spelling, status } of bindings) {
    const row = el("div");
    const name = el("code", null, spelling);
    name.title = flag;
    row.append(name, el("span", null, states[status]));
    report.append(row);
  }
  if (omitted.some((b) => ["--cookies", "--cookies-from-browser"].includes(b.flag))) {
    report.append(
      el(
        "p",
        null,
        t(
          "A local page cannot set another site's cookies. No cookie file was included.",
          "本地网页无法设置其他网站的 Cookie，示例中的 Cookie 文件未打包。",
        ),
      ),
    );
  }
  sourcePanel.append(report);
}
function mediaOutputStem() {
  const field = spec.fields.find((f) => f.key === "--output");
  if (!field) return "";
  const stem = controls.get(field).value.trim();
  if (!/^[\p{L}\p{N}_][\p{L}\p{N}_ .()-]{0,89}$/u.test(stem) || stem.endsWith(".")) {
    throw Error(
      t("Enter a file name without a folder or extension.", "请填写文件名，不要包含路径或扩展名。"),
    );
  }
  return stem;
}
function mediaInvocation() {
  const byKey = (key) => spec.fields.find((f) => f.key === key);
  const sound = controls.get(byKey("sound"))?.value || "original";
  const media = { sound, outputStem: mediaOutputStem() };
  const quality = controls.get(byKey("--format"))?.value;
  const lang = controls.get(byKey("--sub-langs"))?.value;
  const argv = ["yt-dlp", lang || (mediaMode === "local" ? "best" : quality) || "best"];
  const subtitleFormat = controls.get(byKey("--sub-format"))?.value;
  if (subtitleFormat) argv.push(subtitleFormat);
  if (mediaMode === "sample") {
    media.path = "/index.html";
    media.files = clips;
  } else if (mediaMode === "link" && spec.media.links) {
    try {
      media.link = mediaSource(mediaURL.trim()).href;
    } catch (e) {
      throw Error(mediaMessage(e.message?.match(/^media:(.+)$/)?.[1] || "origin"));
    }
  } else {
    const file = files.get(fileSource);
    if (!file) throw Error(t("Choose a local file first.", "请先选择本地文件。"));
    if (spec.entry.target === "captions")
      throw Error(t("Select a source with external subtitles.", "请选择带有外挂字幕的来源。"));
    if (isSaved(file)) {
      if (spec.entry.target !== "grid") throw Error(mediaMessage("saved"));
      fileSource.validate(file.blob);
      media.saved = file.blob;
    } else {
      media.path = "/input." + ext(file.name);
      media.files = { [media.path]: { type: "video/" + ext(file.name), blob: file.blob } };
    }
  }
  if (sound === "replace") {
    const track = files.get(byKey("soundFile"));
    if (!track) throw Error(t("Choose an audio file to merge.", "请选择要合并的音频文件。"));
    media.track = track.blob;
  }
  if (media.link) media.session = takeMediaSession();
  return {
    inputs: [],
    media,
    config: { entry: spec.entry, argv, stdout: spec.stdout, stdin: "" },
    processor: bundle.processor,
  };
}
function confirmMediaOrigin({ origin, port }) {
  const canvas = $("canvas");
  const loading = canvas.firstChild;
  center(
    "link",
    t("Read from another site?", "允许读取其他网站的媒体吗？"),
    t(
      "This page refers to a file on another site. This request omits cookies and requires that site’s permission.",
      "这个网页引用了下方网站的文件。本次读取不发送 Cookie，仍需对方允许跨域访问。",
    ),
  );
  const box = canvas.firstChild;
  box.classList.add("origin-request");
  const allow = button(
    t("Allow once", "仅允许本次"),
    () => {
      if (!allow.isConnected) return;
      canvas.replaceChildren(loading);
      $("cancel").focus({ preventScroll: true });
      port.postMessage(true);
      port.close();
    },
    "primary",
  );
  allow.id = "allow-origin";
  const cancel = button(labels.cancel, () => $("cancel").click(), "secondary");
  const actions = el("div", "origin-actions");
  actions.append(cancel, allow);
  box.append(el("bdi", "destination", origin), actions);
  $("live").textContent = t("Waiting for permission to read ", "等待授权读取 ") + origin;
  cancel.focus();
}
function mediaProgress(data) {
  if (data.phase === "permission") {
    confirmMediaOrigin(data);
    return t("Waiting for permission", "等待确认");
  }
  if (data.phase === "runtime") return t("Preparing page reader…", "正在准备网页解析器…");
  if (data.phase === "retrying") return t("Source busy. Retrying…", "来源网站繁忙，正在重试…");
  if (data.phase === "fetching")
    return (
      t("Reading link", "正在读取链接") +
      (data.bytes
        ? " · " + byteSize(data.bytes) + (data.size ? " / " + byteSize(data.size) : "")
        : "…")
    );
  return data.phase === "processing"
    ? t("Writing tracks", "正在封装音轨") + (data.bytes ? " · " + byteSize(data.bytes) : "…")
    : t("Processing…", "正在处理…");
}
function mediaInputUnchanged() {
  if (!current || current.output) return false;
  const source = mediaMode === "sample" ? clips["/bay-720.webm"] : files.get(fileSource);
  return source === current.file && $("canvas").querySelector("video");
}
function mediaRecovery(code) {
  if (
    spec.media.links &&
    mediaMode === "link" &&
    ["network", "login", "HTTP 401", "HTTP 403", "unsupported", "pageLimit", "limit"].includes(code)
  ) {
    if (offerSiteDownload(true)) return;
    if (spec.media.session && ["login", "HTTP 401", "HTTP 403"].includes(code)) {
      center("shield", mediaHost || location.host, mediaMessage(code));
      offerSignIn();
      return;
    }
  }
  if (!["watchPage", "watchFormat", "watchMedia"].includes(code)) return;
  const formats = tasks.findIndex((task) => task.entry.target === "grid");
  if (formats < 0) return;
  const action = button(
    t("Inspect a saved page", "查看已保存的网页格式"),
    () => {
      switchTask(formats);
      sourcePanel.querySelector('[data-source="local"]').click();
      sourcePanel.querySelector("button[data-field=source]").focus();
    },
    "quiet",
  );
  action.id = "open-formats";
  const box = $("canvas").querySelector(".center");
  box.querySelector("span").textContent = t(
    "Have a saved page or info.json? You can inspect its formats offline.",
    "已有保存的网页或 info.json？可以离线查看格式列表。",
  );
  box.append(action);
}
function mediaPreview() {
  mediaFile = files.get(fileSource) || (mediaMode === "local" ? null : mediaFile);
  const quality = document.getElementsByName("--format")[0];
  if (quality) quality.closest(".field").hidden = mediaMode === "local";
  const file =
    mediaMode === "sample" ? clips["/bay-720.webm"] : mediaMode === "local" ? mediaFile : null;
  if (isSaved(file)) {
    $("status").hidden = true;
    $("previewTitle").textContent = t("Saved metadata", "本地格式信息");
    center(
      "file",
      file.name,
      t(
        "Reads format details only. No scripts or network requests.",
        "只读取格式信息，不执行网页脚本，不访问网络。",
      ),
    );
  } else if (file) {
    $("previewTitle").textContent = t("Source preview", "源视频预览");
    showFile(file);
  } else {
    $("status").hidden = true;
    const online = mediaMode === "link";
    let watch = false;
    let address;
    if (online && mediaURL.trim()) {
      try {
        address = mediaSource(mediaURL.trim());
        watch = !spec.media.session && !spec.media.extension && !!watchURL(address);
      } catch (err) {
        const issue = err.message?.match(/^media:(.+)$/)?.[1] || "origin";
        center("link", t("Check this link", "请检查链接"), mediaMessage(issue));
        return;
      }
    }
    if (online && !watch && quality?.value === "best" && /\.(mp4|webm)(?:[?#]|$)/i.test(mediaURL)) {
      quality.closest(".field").hidden = true;
    }
    if (watch) {
      center(
        "video",
        t("YouTube · Experimental", "YouTube · 实验功能"),
        spec.entry.target === "captions"
          ? mediaMessage("watchCaptions")
          : t(
              "Requires a public page and a single file that permit browser access. Live downloads are unverified.",
              "需要公开页面和视频文件都允许跨域读取。尚未验证真实网站下载。",
            ),
      );
      return;
    }
    if (online && spec.media.extension && !hostAllowed) {
      center(
        "shield",
        t("Access one media site", "授权访问媒体站"),
        t(
          "Enter a link, then allow access in your browser. Only this site will be requested.",
          "输入链接后点「授权并处理」，再在浏览器中确认。仅申请下方站点的访问权限。",
        ),
      );
      $("canvas").firstChild.append(el("bdi", "destination", mediaHost));
      return;
    }
    if (address) {
      const signed = $("use-session")?.checked;
      center(
        "link",
        t("Ready to read media", "准备读取媒体"),
        signed
          ? t(
              "Your browser will use your sign-in for this run only.",
              "本次任务会使用登录状态。下次默认匿名访问。",
            )
          : t(
              "The request will be anonymous. Limit 512 MiB.",
              "本次请求不带 Cookie，最多读取 512 MiB。",
            ),
      );
      offerSiteDownload(false);
      offerDiskSave(address);
      if (spec.media.session) offerSignIn();
      return;
    }
    center(
      online ? "link" : "upload",
      online ? t("Ready for a link", "等待输入链接") : t("Choose a video", "选择视频"),
      online
        ? t(
            "Choose a download link or video page. In-app reads are limited to 512 MiB.",
            "输入下载链接或媒体页地址。页内读取上限为 512 MiB。",
          )
        : t("Your file stays on this device.", "文件仅在此设备上处理。"),
    );
  }
}
function mediaFormats(text) {
  let rows;
  try {
    rows = JSON.parse(text);
  } catch {
    return null;
  }
  if (!Array.isArray(rows) || !rows.length || rows.some((row) => !row || typeof row !== "object"))
    return null;
  const list = el("ul", "media-formats");
  const labels = {
    video: t("Video only", "仅视频"),
    audio: t("Audio only", "仅音频"),
    combined: t("Video + audio", "音视频"),
  };
  for (const row of rows.slice(0, 100)) {
    const item = el("li");
    const desc = el("div", "meta");
    const res = row.height ? (row.width ? row.width + " × " + row.height : row.height + "p") : "";
    const name = [res, String(row.ext || "").toUpperCase()].filter(Boolean).join(" · ");
    const detail = [labels[row.kind], row.video, row.audio].filter(Boolean);
    if (row.format_id && row.format_id !== row.ext) detail.push("ID " + row.format_id);
    desc.append(el("strong", null, name), el("span", null, detail.join(" · ")));
    item.append(icon(row.kind === "audio" ? "audio" : "video", 20), desc);
    if (row.filesize > 0) item.append(el("span", "muted", byteSize(row.filesize)));
    list.append(item);
  }
  return list;
}
function mediaPlayer(file) {
  const type = { mp4: "video/mp4", webm: "video/webm", weba: "audio/webm", m4a: "audio/mp4" }[
    ext(file.name)
  ];
  const sound = type.startsWith("audio");
  const player = el(sound ? "audio" : "video");
  const frame = el("div", "center player" + (sound ? " listening" : ""));
  player.controls = true;
  player.preload = "metadata";
  player.playsInline = true;
  player.onerror = () => {
    if (player.isConnected)
      center(
        "file",
        file.name,
        t("This browser cannot preview the codec.", "当前浏览器无法播放此编码。"),
      );
  };
  player.src = link(file.blob || file.bytes, type);
  if (sound) frame.append(icon("audio", 48), el("strong", null, file.name));
  frame.append(player);
  $("canvas").replaceChildren(frame);
}
function mediaMessage(key) {
  if (spec.media.extension) {
    if (key === "permission")
      return t(
        "Site access was not granted. Retry or choose a local file.",
        "未获得站点授权。可以重试，或选择本地文件。",
      );
    if (key === "login" || key === "HTTP 401")
      return t(
        "This file requires sign-in. Choose a public file or a local copy.",
        "此文件需要登录。请选择公开媒体或本地文件。",
      );
    if (key === "network")
      return t(
        "Unable to read public media. Check site access, the network and redirects.",
        "无法读取公开媒体，请检查站点授权、网络和重定向。",
      );
  }
  if (mediaHost) {
    if (key === "site" || key === "origin")
      return t("Use a link or path on ", "请使用此站点的链接或路径 · ") + mediaHost;
    if (key === "network")
      return (
        t(
          "Could not read the link. Check the network, CORS permission and redirects at ",
          "无法读取链接。请检查网络、跨域授权及重定向设置 · ",
        ) + mediaHost
      );
    if (key === "HTTP 401" || key === "login")
      return (
        t("Sign in at ", "请先登录 ") +
        mediaHost +
        t(" and allow sign-in for this run.", "，再勾选「本次使用登录状态」重试。") +
        (key === "login" ? "" : " (HTTP 401)")
      );
  }
  const messages = {
    name: t("Keep the original file extension.", "请保留视频原来的扩展名。"),
    container: t(
      "The response does not match the video file type.",
      "来源返回的内容与视频格式不符。",
    ),
    site: t("Choose a link on this HTTPS site.", "请使用与本页同源的 HTTPS 链接。"),
    origin: spec.media.session
      ? t(
          "Use a link on this site. The page and media must share an HTTPS origin.",
          "请使用本站链接，网页和媒体须与本站同源。",
        )
      : t(
          "Use a public HTTPS URL from an allowed source.",
          "请使用公开的 HTTPS 地址。仅允许同源或本次授权的来源。",
        ),
    network: spec.media.session
      ? t(
          "Could not read this link. Check your connection and use a direct path without redirects.",
          "无法读取本站链接。请检查网络，并使用不跳转的地址。",
        )
      : t(
          "This site may block browser access (CORS), redirect, or be offline. Try a direct link or local file.",
          "无法读取链接。网站可能限制跨域访问、发生跳转或网络不可用，请尝试直链或本地文件。",
        ),
    saved: t(
      "Choose a saved YouTube page or yt-dlp info JSON containing formats (up to 8 MiB).",
      "请选含格式信息的 YouTube 网页或 yt-dlp 的 info.json，文件上限 8 MiB。",
    ),
    limit: t(
      "Media is limited to 512 MiB. Try saving a direct link to disk.",
      "媒体大小上限为 512 MiB，较大的直链视频可尝试直接存盘。",
    ),
    pageLimit: t("Pages and text are limited to 2 MiB.", "网页和文本最多 2 MiB。"),
    watch: t("Use a link to a single YouTube video.", "请填写单个 YouTube 视频的链接。"),
    watchPage: t(
      "The browser could not read the YouTube page. Check the network or use a local file. The site may restrict cross-origin access.",
      "浏览器无法读取 YouTube 页面。可能是跨域限制或网络不可用，可改用本地视频。",
    ),
    watchMedia: t(
      "The browser could read the YouTube page but could not access its media file.",
      "已读取 YouTube 页面，但浏览器无法访问视频文件。",
    ),
    watchFormat: t(
      "This YouTube page has no accessible single file matching your settings. Login, protected streams and player scripts are unsupported.",
      "此 YouTube 页面未提供符合设置的可读单文件。暂不支持登录、受保护的流或播放器脚本。",
    ),
    watchCaptions: t(
      "YouTube subtitles are unsupported. Select the sample or an HTML5 page with captions.",
      "暂不支持 YouTube 字幕，请选择样片或带有字幕的 HTML5 媒体页。",
    ),
    requests: t("The page needs too many requests.", "该页面需要的请求过多。"),
    captions: t(
      "No VTT or SRT subtitles in this language. Try the default track.",
      "未找到此语言的 VTT 或 SRT 字幕，请尝试默认语言。",
    ),
    audio: t("No audio track found in the source.", "没有找到音轨，请更换文件。"),
    video: t("No video track found.", "没有找到视频轨道。"),
    quality: t("No matching format. Try Best available.", "没有匹配的画质，请选择可用的最高画质。"),
    codec: t("Unsupported media or incompatible tracks.", "文件格式不受支持，或音视频轨道不兼容。"),
    stream: t(
      "Streaming manifests are not supported. Use a direct file.",
      "暂不支持流媒体清单，请使用文件直链。",
    ),
    empty: t("Empty file.", "文件为空。"),
  };
  if (
    !spec.media.session &&
    !spec.media.extension &&
    mediaMode === "link" &&
    ["network", "unsupported", "stream"].includes(key) &&
    /(^|\.)(youtube\.com|youtu\.be|youtube-nocookie\.com)$/.test(new URL(mediaURL).hostname)
  )
    return t(
      "YouTube did not provide a browser-readable public video. Login, player scripts and protected streams are unsupported.",
      "无法从 YouTube 读取公开视频。可能存在跨域限制，或需要登录、播放器脚本。可改用有权使用的本地视频。",
    );
  if (key === "HTTP 401" || key === "login") {
    const message = spec.media.session
      ? t(
          "Sign in on this site, then select “Use my sign-in for this run”.",
          "请先在本站登录，再勾选「本次使用本站登录状态」重试。",
        )
      : t(
          "This link requires sign-in. In-app previews do not send cookies.",
          "该链接需要登录，页内预览不发送 Cookie。",
        );
    return key === "login" ? message : message + " (HTTP 401)";
  }
  if (key === "HTTP 403")
    return t(
      "Access denied. Check that you have permission and the link is current. (HTTP 403)",
      "访问被拒绝。请确认有权访问，且链接未过期。 (HTTP 403)",
    );
  if (key === "HTTP 429")
    return t(
      "Too many requests. Try again later. (HTTP 429)",
      "请求过于频繁，请稍后重试。 (HTTP 429)",
    );
  if (/^HTTP 50[234]$/.test(key))
    return (
      t(
        "The source is temporarily unavailable. Try again later.",
        "来源网站暂时不可用，请稍后重试。",
      ) +
      " (" +
      key +
      ")"
    );
  if (/^HTTP \d+$/.test(key)) return t("Source returned ", "来源网站返回了 ") + key;
  return messages[key] || t("No supported MP4 or WebM found.", "未找到可用的 MP4 或 WebM 视频。");
}
