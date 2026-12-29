// Some libraries probe the target ABI before choosing a code path. Answer
// from the worker's POSIX model only. No host processes or shell commands.
export function spawnSync(file, args = [], options = {}) {
  if (!Array.isArray(args)) {
    options = args;
    args = [];
  }
  if (typeof options === "string") options = { encoding: options };
  let result;
  if (!options.shell && args.length <= 1) {
    const [option] = args;
    if (
      (file === "node" || file === process.execPath) &&
      ["--version", "-v"].includes(option)
    )
      result = process.version;
    if (file === "getconf" && option === "LONG_BIT") result = "32";
    if (file === "pwd" && !args.length) result = process.cwd();
    if (file === "uname") {
      if (!args.length || option === "-s" || option === "--kernel-name")
        result = "Linux";
      if (option === "-m" || option === "--machine") result = process.arch;
    }
  }
  if (result === undefined) {
    const error = Object.assign(
      new Error("Command unavailable in the browser: " + file),
      {
        code: "ENOENT",
        errno: -2,
        path: file,
        syscall: "spawnSync " + file,
        spawnargs: args,
      },
    );
    return {
      error,
      pid: 0,
      status: null,
      signal: null,
      stdout: null,
      stderr: null,
      output: null,
    };
  }
  const encode = (s) =>
    options.encoding && options.encoding !== "buffer"
      ? Buffer.from(s).toString(options.encoding)
      : Buffer.from(s);
  const stdout = encode(result + "\n"),
    stderr = encode("");
  return {
    pid: 0,
    status: 0,
    signal: null,
    stdout,
    stderr,
    output: [null, stdout, stderr],
  };
}

export function execFileSync(...args) {
  const job = spawnSync(...args);
  if (job.error) throw job.error;
  return job.stdout;
}
