// Only the repository-independent diff and merge operations use this ABI.
// A run gets fresh memory and cannot access a checkout or a filesystem.
async function gitBlobId(bytes, full) {
  const header = encodeText.encode("blob " + bytes.length + "\0");
  const data = new Uint8Array(header.length + bytes.length);
  data.set(header);
  data.set(bytes, header.length);
  const hash = await crypto.subtle.digest("SHA-1", data);
  return Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, "0"))
    .join("")
    .slice(0, full ? 40 : 7);
}
async function execute({ wasm }, argv, stdin, entry, inputs) {
  const zh = entry.language === "zh";
  const diff = entry.operation === "diff";
  const options = argv.slice(2, -inputs.length);
  const has = (...names) => names.some((key) => options.includes(key));
  function value(key, fallback) {
    const pos = options.indexOf(key);
    if (pos >= 0) return options[pos + 1];
    return options.find((x) => x.startsWith(key + "="))?.slice(key.length + 1) ?? fallback;
  }
  const api = new WebAssembly.Instance(wasm).exports;
  function put(bytes) {
    const address = api.allocate(bytes.length);
    if (!address) throw Error("Out of xdiff memory");
    new Uint8Array(api.memory.buffer, address, bytes.length).set(bytes);
    return address;
  }
  const data = [];
  for (const { bytes } of inputs) {
    if (bytes.length > 4 * 1024 * 1024 || bytes.includes(0))
      throw Error(
        zh ? "请使用不超过 4 MiB 的 UTF-8 文本文件。" : "Choose UTF-8 text files up to 4 MiB each.",
      );
    let lines = 1;
    for (const b of bytes)
      if (b === 10 && ++lines > 100000)
        throw Error(zh ? "每个文件最多 10 万行。" : "Limit each file to 100,000 lines.");
    try {
      new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    } catch {
      throw Error(zh ? "请选择 UTF-8 文本文件。" : "Use UTF-8 text files.");
    }
    data.push(put(bytes), bytes.length);
  }
  const algorithm = value(
    "--diff-algorithm",
    options.find((x) => ["--minimal", "--patience", "--histogram"].includes(x))?.slice(2) ??
      "myers",
  );
  let flags = { myers: 0, minimal: 1, patience: 1 << 14, histogram: 1 << 15 }[algorithm];
  let status;
  if (diff) {
    if (!has("--no-indent-heuristic")) flags |= 1 << 23;
    if (has("-w", "--ignore-all-space")) flags |= 2;
    if (has("-b", "--ignore-space-change")) flags |= 4;
    if (has("--ignore-space-at-eol")) flags |= 8;
    if (has("--ignore-cr-at-eol")) flags |= 16;
    if (has("--ignore-blank-lines")) flags |= 128;
    const context =
      options.find((x) => /^-U\d+$/.test(x))?.slice(2) ?? value("-U", value("--unified", 3));
    status = api.compare(...data, flags, Number(context), Number(value("--inter-hunk-context", 0)));
  } else {
    const names = inputs.map(({ path }) => put(encodeText.encode(path + "\0")));
    const style = has("--diff3") ? 1 : has("--zdiff3") ? 2 : 0;
    const favor = has("--ours") ? 1 : has("--theirs") ? 2 : has("--union") ? 3 : 0;
    status = api.merge(...data, ...names, flags, style, favor, Number(value("--marker-size", 7)));
  }
  if (status < 0 || api.length() > maxOutput)
    throw Error(zh ? "结果过大，或内存不足。" : "Output or memory limit exceeded.");
  const body = new Uint8Array(api.memory.buffer, api.data(), api.length());
  if (!diff)
    return {
      output: body.slice(),
      rc: Math.min(status, 127),
      count: status,
      logs:
        status && !has("-q", "--quiet")
          ? "Git merge-file: " + status + (zh ? " 处冲突" : " conflict(s)")
          : "",
    };
  if (!body.length) return { output: new Uint8Array(), rc: 0 };
  const [a, b] = inputs.map(({ path }, i) => (has("--no-prefix") ? "" : i ? "b/" : "a/") + path);
  const [before, after] = await Promise.all(
    inputs.map(({ bytes }) => gitBlobId(bytes, has("--full-index"))),
  );
  const header = encodeText.encode(
    "diff --git " +
      a +
      " " +
      b +
      "\nindex " +
      before +
      ".." +
      after +
      " 100644\n--- " +
      a +
      "\n+++ " +
      b +
      "\n",
  );
  const output = new Uint8Array(header.length + body.length);
  output.set(header);
  output.set(body, header.length);
  return {
    output,
    rc: 1,
    logs: "git diff --no-index: " + (zh ? "发现差异" : "files differ") + " (1)",
  };
}
