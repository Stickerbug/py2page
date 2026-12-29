// A small REST transport shared by the gh profiles and declarative TOML clients.
const menu = selectInput(
  "task",
  spec.tasks.map((task, i) => [String(i), task.title]),
  "0",
);
const tasks = spec.tasks;
let index = 0,
  repo = "",
  responseData,
  activeRequest;
const secret = input("api-token", "", "password");
secret.autocomplete = "new-password";
secret.placeholder = t("Optional for public reads", "公开查询可留空");
const access = el("details");
access.id = "access";
access.append(
  el("summary", null, t("Authentication", "身份验证")),
  labeled(t("Bearer token", "访问令牌"), secret),
  tip(
    t("Sent only to ", "仅发送至 ") +
      spec.origin +
      t(". Cleared after each request.", "，每次请求后清空。"),
  ),
);
const form = el("form", "client-form");
form.id = "request";
const controls = new Map();
let source = null;
const editor = input("file-editor", "", "textarea");
const editArea = labeled(
  t("Remote text · or choose a local replacement", "远端文本 · 也可选择本机文件替换"),
  editor,
);
editArea.hidden = true;
editor.style.fontFamily = "var(--mono)";
editor.style.minHeight = "180px";
const original = act(
  "original-file",
  t("Download original", "下载原文件"),
  () => {
    if (source?.bytes) download(source.name, source.bytes, "application/octet-stream");
  },
  "tool-btn mini",
  "download",
);
const lookup = act(
  "lookup-file",
  t("Read current version", "读取当前版本"),
  () => {
    try {
      for (const key of ["repo", "path"]) if (!$("arg-" + key).reportValidity()) return;
      const info = requestInfo();
      const ref = $("arg-branch").value;
      info.url += ref ? "?ref=" + encodeURIComponent(ref) : "";
      info.task = { method: "GET" };
      info.lookupFile = true;
      send(info);
    } catch (e) {
      feedback(e.message, true);
    }
  },
  "tool-btn mini",
  "download",
);
function clearSource() {
  source = null;
  editArea.hidden = original.hidden = true;
  editor.value = "";
  const input = $("arg-content");
  if (input?.type === "file") input.required = true;
  if ($("arg-sha")) $("arg-sha").value = "";
}
function acceptFile(data) {
  if (data?.type !== "file" || !/^[0-9a-f]{40}$/.test(data.sha))
    throw Error(t("Choose a regular file.", "请选择普通文件。"));
  clearSource();
  $("arg-sha").value = data.sha;
  source = { name: data.name };
  if (data.encoding === "base64" && typeof data.content === "string") {
    source.bytes = Uint8Array.from(atob(data.content), (x) => x.charCodeAt(0));
    original.hidden = false;
    if (!source.bytes.includes(0) && source.bytes.length <= 1048576) {
      try {
        source.text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(
          source.bytes,
        );
        editor.value = source.text;
        editArea.hidden = false;
        $("arg-content").required = false;
      } catch {
        /* A binary file can still be downloaded or replaced. */
      }
    }
  }
}
const method = el("span", "chip");
const preview = el("div", "client-path");
preview.id = "request-preview";
const submit = el("button", "tool-btn solid client-run");
submit.type = "submit";
submit.id = "send";
const stop = act("abort", t("Cancel", "取消"), () => activeRequest?.abort());
stop.hidden = true;
const response = box("");
response.id = "response";
response.setAttribute("aria-live", "polite");
const status = el("span", "chip");
const raw = act(
  "raw-view",
  "JSON",
  () => renderResponse(!response.querySelector("pre")),
  "tool-btn mini",
);
const save = act(
  "save-json",
  t("Download", "下载"),
  () => download("response.json", JSON.stringify(responseData, null, 2) + "\n", "application/json"),
  "tool-btn mini",
  "download",
);
const tools = box("client-tools push", raw, save);
function resetResponse() {
  tools.hidden = status.hidden = true;
  responseData = undefined;
  const note = box(
    "empty-note",
    icon("cloud", 30),
    el("p", null, t("Run a request to see the response.", "发送请求后在这里查看结果。")),
  );
  note.append(tip(t("Nothing is sent when the page opens.", "打开页面时不会发出请求。")));
  response.replaceChildren(note);
}
function fieldInput(f) {
  const node =
    f.kind === "select"
      ? selectInput("arg-" + f.key, f.choices, String(f.value))
      : input(
          "arg-" + f.key,
          "",
          ["number", "textarea", "file"].includes(f.kind)
            ? f.kind
            : f.kind === "bool"
              ? "checkbox"
              : "text",
        );
  node.name = f.key;
  if (f.kind === "bool") node.checked = !!f.value;
  else if (f.kind !== "file") {
    node.value = f.value || (f.kind === "repo" ? repo : "");
    node.required = f.required;
  } else node.required = true;
  if (f.kind === "repo") node.placeholder = "owner/repository";
  if (f.kind === "number") {
    node.min = f.min ?? 1;
    node.max = f.max ?? 2147483647;
  }
  controls.set(f, node);
  return node;
}
function pathField(value, kind) {
  const parts = kind === "repo" || kind === "path" ? value.split("/") : [value];
  if (
    (kind === "repo" && parts.length !== 2) ||
    parts.some((x) => !x || x === "." || x === ".." || /[\\\/\0-\x1f]/.test(x))
  )
    throw Error(t("Check the repository or path.", "请检查仓库名或路径。"));
  return parts.map(encodeURIComponent).join("/");
}
function requestInfo(validate = false) {
  const task = tasks[index];
  let path = task.path;
  const query = new URLSearchParams(),
    body = Object.create(null);
  let file;
  for (const [f, c] of controls) {
    let value = f.kind === "bool" ? c.checked : c.value;
    if (value === "" && !f.required) continue;
    if (f.location === "path") {
      const part = value ? pathField(value, f.kind) : "{" + f.key + "}";
      path = path.replaceAll("{" + f.key + "}", part);
    } else if (f.location === "query") query.set(f.key, String(value));
    else if (f.kind === "file") {
      file = c.files[0];
      if (!file && source?.text !== undefined) {
        const text = source.text.includes("\r\n")
          ? editor.value.replaceAll("\n", "\r\n")
          : editor.value;
        if (validate && text === source.text)
          throw Error(t("Make a change first.", "请先修改文件内容。"));
        file = new File([text], source.name);
      }
      if (validate && (!file || file.size > 4194304))
        throw Error(t("Choose a file up to 4 MiB.", "请选择最大 4 MiB 的文件。"));
      body[f.key] = file ? file.name + " · " + sizeText(file.size) : "";
    } else body[f.key] = f.kind === "number" ? Number(value) : value;
  }
  const url = spec.origin + "/" + path + (query.size ? "?" + query : "");
  if (new URL(url).origin !== new URL(spec.origin).origin) throw Error("Invalid origin");
  return { task, url, body, file };
}
function update(e) {
  if (source && ["arg-repo", "arg-path", "arg-branch"].includes(e?.target.id)) clearSource();
  if (e?.target.id === "arg-content")
    editArea.hidden = !!e.target.files?.length || source?.text === undefined;
  resetResponse();
  feedback();
  try {
    preview.textContent = requestInfo().url;
  } catch {
    preview.textContent = spec.origin + "/" + tasks[index].path;
  }
}
function showTask() {
  const task = tasks[index];
  clearSource();
  method.textContent = task.method;
  controls.clear();
  const grid = box("client-grid");
  for (const f of task.fields) {
    const c = fieldInput(f);
    const label = labeled(f.label, c);
    if (f.kind === "bool") label.className = "client-tools";
    if (!["number", "select"].includes(f.kind)) label.classList.add("full-row");
    grid.append(label);
  }
  if (task.fields.some((f) => f.kind === "file")) {
    clearSource();
    grid.append(box("client-tools full-row", lookup, original));
    editArea.classList.add("full-row");
    grid.append(editArea);
  }
  submit.replaceChildren(
    icon(task.method === "GET" ? "right" : "eye", 16),
    task.method === "GET" ? t("Send request", "发送请求") : t("Review request", "检查写入请求"),
  );
  form.replaceChildren(labeled(t("Operation", "操作"), menu), grid, access, preview, submit, stop);
  update();
}
function renderResponse(json) {
  const data = responseData;
  const list = Array.isArray(data) ? data : data?.workflow_runs;
  const repoDetails = !!data?.full_name && !!data?.html_url;
  raw.hidden = !list && !repoDetails;
  raw.textContent = json ? t("Preview", "预览") : "JSON";
  if (json || raw.hidden) {
    const text = JSON.stringify(data, null, 2);
    response.replaceChildren(
      el("pre", "client-code", text.slice(0, 100000) + (text.length > 100000 ? "\n…" : "")),
    );
    return;
  }
  const records = list || [data];
  const wrapper = box("api-results");
  for (const item of records.slice(0, 100)) {
    const label =
      item?.title ||
      item?.full_name ||
      item?.name ||
      item?.tag_name ||
      item?.login ||
      JSON.stringify(item).slice(0, 160);
    const link = el("strong", null, String(label));
    if (typeof item?.html_url === "string" && /^https:\/\/github\.com\//i.test(item.html_url)) {
      const anchor = el("a", null, String(label));
      anchor.href = item.html_url;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      link.replaceChildren(anchor);
    }
    const info = [
      item?.number ? "#" + item.number : "",
      item?.user?.login || item?.actor?.login || "",
      item?.description || "",
      item?.updated_at?.slice?.(0, 10) || "",
    ]
      .filter(Boolean)
      .join(" · ");
    const state = String(item?.conclusion || item?.state || item?.status || "");
    wrapper.append(
      box(
        "commit-row",
        icon("repo", 18),
        box("", link, el("small", null, info)),
        el("span", null, state),
      ),
    );
    if (repoDetails)
      for (const [key, title] of [
        ["default_branch", t("Default branch", "默认分支")],
        ["language", t("Language", "语言")],
        ["stargazers_count", "Stars"],
        ["forks_count", "Forks"],
      ]) {
        if (item[key] != null)
          wrapper.append(
            box(
              "commit-row",
              box("", el("strong", null, title)),
              el("code", null, String(item[key])),
            ),
          );
      }
  }
  if (!records.length)
    wrapper.append(el("p", "empty-note", t("No matching records.", "没有匹配的记录。")));
  if (records.length > 100)
    wrapper.append(tip(t("Showing the first 100 results.", "仅显示前 100 条。")));
  response.replaceChildren(wrapper);
}
async function readResponse(res) {
  if (!res.body) return null;
  const reader = res.body.getReader(),
    decode = new TextDecoder();
  let total = 0,
    text = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    if ((total += value.byteLength) > 8388608) {
      await reader.cancel();
      throw Error(t("Response exceeds 8 MiB.", "响应超过 8 MiB。"));
    }
    text += decode.decode(value, { stream: true });
  }
  text += decode.decode();
  return text ? JSON.parse(text) : null;
}
async function send({ task, url, body, file, lookupFile }) {
  if (activeRequest) return;
  activeRequest = new AbortController();
  const timeout = setTimeout(() => activeRequest.abort(), spec.timeout * 1000);
  form.querySelectorAll("input,textarea,select").forEach((x) => (x.disabled = true));
  lookup.disabled = true;
  submit.hidden = true;
  stop.hidden = false;
  feedback(t("Sending request…", "正在发送请求…"));
  resetResponse();
  try {
    const headers = { Accept: "application/json" };
    if (secret.value.trim()) headers.Authorization = "Bearer " + secret.value.trim();
    secret.value = "";
    const init = {
      method: task.method,
      headers,
      signal: activeRequest.signal,
      credentials: "omit",
      redirect: "error",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    };
    if (task.method !== "GET") {
      if (file) {
        const bytes = new Uint8Array(await file.arrayBuffer());
        let raw = "";
        for (let i = 0; i < bytes.length; i += 32768)
          raw += String.fromCharCode(...bytes.subarray(i, i + 32768));
        body.content = btoa(raw);
      }
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    const res = await fetch(url, init);
    const data = await readResponse(res);
    if (res.status === 401)
      throw Error(
        "HTTP 401 · " +
          t(
            "Authentication failed. Check the token and the network gateway.",
            "认证失败，请检查令牌和网络网关。",
          ),
      );
    if (!res.ok)
      throw Error(
        "HTTP " + res.status + " · " + String(data?.message || res.statusText).slice(0, 250),
      );
    if (lookupFile) {
      acceptFile(data);
      status.textContent = "HTTP " + res.status;
      status.hidden = tools.hidden = false;
      responseData = data;
      raw.hidden = true;
      response.replaceChildren(
        el("pre", "client-code", source.text ?? data.name + " · " + sizeText(data.size)),
      );
      feedback(
        t(
          "Version loaded. GitHub will check the SHA before replacing this file.",
          "已读取当前版本。写入前 GitHub 会核对文件 SHA。",
        ),
      );
      return;
    }
    if (task.command === "gh pr merge" && data?.merged === false)
      throw Error(String(data.message || "Merge rejected"));
    responseData =
      task.command === "gh issue list" && Array.isArray(data)
        ? data.filter((i) => !i.pull_request)
        : data;
    status.textContent = "HTTP " + res.status;
    status.hidden = tools.hidden = false;
    renderResponse(false);
    feedback();
    if (task.command === "gh api · Contents" && data?.content?.sha) {
      $("arg-sha").value = data.content.sha;
      if (source && !editArea.hidden) source.text = editor.value;
    }
  } catch (e) {
    const warning =
      task.method === "GET"
        ? ""
        : t(" Verify remote state before retrying.", " 重试前请确认远端状态。");
    const msg =
      e.name === "AbortError"
        ? t("Stopped or timed out.", "请求已取消或超时。")
        : e instanceof TypeError
          ? t(
              "Could not connect. Check the host, network and CORS policy.",
              "连接失败，请检查站点、网络和跨域设置。",
            )
          : e.message;
    feedback(msg + warning, true);
  } finally {
    clearTimeout(timeout);
    activeRequest = null;
    lookup.disabled = false;
    stop.hidden = true;
    submit.hidden = false;
    form.querySelectorAll("input,textarea,select").forEach((x) => (x.disabled = false));
  }
}
menu.onchange = () => {
  const old = tasks[index];
  const f = old.fields.find((f) => f.kind === "repo");
  if (f) repo = controls.get(f).value;
  index = Number(menu.value);
  showTask();
};
form.oninput = update;
form.onsubmit = (e) => {
  e.preventDefault();
  try {
    const info = requestInfo(true);
    if (info.task.method === "GET") return void send(info);
    const detail = info.task.method + " " + info.url + "\n\n" + JSON.stringify(info.body, null, 2);
    ask(t("Review remote change", "确认远端更改"), detail, t("Send now", "确认发送"), () =>
      send(info),
    );
  } catch (err) {
    feedback(err.message, true);
  }
};
main.append(
  header(el("span", "chip", spec.name === "gh" ? "gh · REST" : "JSON")),
  message,
  box(
    "client-panes",
    box(
      "client-panel",
      box("panel-head", el("h2", null, t("Request", "请求")), box("push", method)),
      box("panel-content", form),
    ),
    box(
      "client-panel",
      box("panel-head", el("h2", null, t("Response", "响应")), status, tools),
      response,
    ),
  ),
  credits(spec.name === "gh" ? "GitHub REST API" : "JSON API"),
);
showTask();
