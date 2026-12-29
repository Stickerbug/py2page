// Use the official Pandoc options object. Never load filters, templates,
// referenced remote resources or external programs from a user's command.
async function execute({ glue, wasm, shim }, argv, stdin, entry, [input]) {
  const api = await glue.createPandocInstance(wasm, shim);
  const options = { ...entry.document, "input-files": [input.path] };
  // Keep the command as supplied. Only editable switches need translation.
  for (let i = 1; i < argv.length; i++) {
    const [flag, inline] = argv[i].split("=", 2);
    if (!Object.hasOwn(entry.options, flag)) continue;
    const key = entry.options[flag];
    if (key === "wrap") options[key] = inline ?? argv[++i];
    else if (["toc-depth", "columns", "shift-heading-level-by"].includes(key))
      options[key] = Number(inline ?? argv[++i]);
    else options[key] = true;
  }
  const name = options["output-file"];
  const result = await api.convert(options, null, { [input.path]: new Blob([input.bytes]) });
  if (result.stderr) throw Error(result.stderr);
  const file = result.files[name];
  if (!file) throw Error("Pandoc returned no document");
  if (file.size > maxOutput) throw Error("Document exceeds 16 MiB");
  let preview;
  // Read back the actual Word output. The UI projects a small subset of HTML
  // onto fresh text and table nodes, without embedding an active document.
  if (options.to === "docx" && file.size <= 1024 * 1024) {
    try {
      const back = await api.convert({ from: "docx", to: "html", "input-files": [name] }, null, {
        [name]: file,
      });
      if (!back.stderr && back.stdout) preview = back.stdout.slice(0, 64000);
    } catch {
      /* A missing preview should not suppress a valid download. */
    }
  }
  const logs = result.warnings
    .map((w) => (typeof w === "string" ? w : JSON.stringify(w)))
    .join("\n");
  return { name, output: new Uint8Array(await file.arrayBuffer()), logs, preview };
}
