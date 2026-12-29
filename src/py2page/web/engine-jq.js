async function execute({ glue }, argv, stdin) {
  const query = argv.pop();
  if (query.startsWith("-") || argv.some((s) => s.includes("\0")) || query.includes("\0"))
    throw Error("Parenthesize filters starting with - and omit NUL characters.");
  const { stdout, stderr, exitCode } = await glue.raw(stdin, query, argv.slice(1));
  return { text: stdout, logs: stderr, rc: exitCode };
}
