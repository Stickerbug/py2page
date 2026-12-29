async function execute({ glue, wasm }, argv, stdin) {
  await glue.default({ module_or_path: wasm });
  const config = {},
    lint = {};
  for (let i = 2; i < argv.length; i++) {
    const [flag, arg] = argv[i].split("=", 2);
    if (flag === "-" || flag === "--isolated") continue;
    if (flag === "--preview") {
      config.preview = true;
      continue;
    }
    const value = arg ?? argv[++i];
    if (flag === "--line-length") config["line-length"] = Number(value);
    else if (flag === "--target-version") config["target-version"] = value;
    else if (flag === "--select" || flag === "--ignore")
      lint[flag.slice(2)] = value.split(",").map((x) => x.trim());
    else throw Error("Unknown Ruff option " + flag);
  }
  const workspace = new glue.Workspace({ ...config, lint }, glue.PositionEncoding.Utf32);
  try {
    if (argv[1] === "format") return { text: workspace.format(stdin) };
    const findings = workspace
      .check(stdin)
      .map(({ code, message, start_location, end_location }) => ({
        code,
        message,
        location: start_location,
        end_location,
      }));
    findings.sort(
      (a, b) =>
        a.location.row - b.location.row ||
        a.location.column - b.location.column ||
        String(a.code).localeCompare(String(b.code)),
    );
    return {
      text: JSON.stringify(findings, null, 2) + "\n",
      rc: findings.length ? 1 : 0,
      logs: findings.length + " diagnostic(s)",
    };
  } finally {
    workspace.free();
  }
}
