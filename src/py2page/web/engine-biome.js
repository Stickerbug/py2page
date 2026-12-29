// A single, private Biome project. Only source text is parsed, never executed.
async function execute({ glue, wasm }, argv, stdin, entry) {
  glue.initSync({ module: wasm });
  const workspace = new glue.Workspace();
  try {
    const formatter = {};
    for (let i = 2; i < argv.length; i++) {
      const [flag, arg] = argv[i].split("=", 2);
      if (flag === "--write") continue;
      const value = arg ?? argv[++i];
      if (flag === "--indent-width") formatter.indentWidth = Number(value);
      else if (flag === "--line-width") formatter.lineWidth = Number(value);
      else if (flag === "--indent-style") formatter.indentStyle = value;
      else if (flag === "--line-ending") formatter.lineEnding = value;
      else if (flag !== "--stdin-file-path")
        throw Error("Unknown Biome option " + flag);
    }
    const { projectKey } = workspace.openProject({
      path: "/",
      openUninitialized: true,
    });
    const params = { projectKey, path: "/" + entry.filename };
    workspace.updateSettings({ projectKey, configuration: { formatter } });
    workspace.openFile({
      ...params,
      content: { type: "fromClient", content: stdin, version: 1 },
    });
    const lint = argv[1] === "lint";
    const report = workspace.pullDiagnostics({
      ...params,
      categories: lint ? ["syntax", "lint"] : ["syntax"],
      maxDiagnostics: 1000,
    });
    if (!lint) {
      if (report.parseErrors)
        throw Error(report.diagnostics[0]?.description || "Invalid source");
      return { text: workspace.formatFile(params).code };
    }
    const findings = report.diagnostics.map(
      ({ category, severity, description, location }) => ({
        category,
        severity,
        description,
        byteRange: location.span,
      }),
    );
    return {
      text: JSON.stringify(findings, null, 2) + "\n",
      rc: report.errors ? 1 : 0,
      logs:
        report.errors +
        " error(s), " +
        report.warnings +
        " warning(s), " +
        report.skippedDiagnostics +
        " skipped",
    };
  } catch (error) {
    throw Error(error?.description || error?.message || String(error));
  } finally {
    workspace.free();
  }
}
