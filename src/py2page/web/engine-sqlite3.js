// Serialize scalars individually to preserve 64-bit integers in JSON. BLOBs
// get a printable hex representation in both text export modes.
function scalar(value, json) {
  if (value instanceof Uint8Array)
    value = "X'" + Array.from(value, (b) => b.toString(16).padStart(2, "0")).join("") + "'";
  if (json) return typeof value === "bigint" ? String(value) : JSON.stringify(value);
  const s = value == null ? "" : String(value);
  return /[",\n\r]/.test(s) ? '"' + s.replaceAll('"', '""') + '"' : s;
}
async function execute({ glue, wasm }, argv, stdin, entry, [input]) {
  if (new TextDecoder().decode(input.bytes.subarray(0, 16)) !== "SQLite format 3\0")
    throw Error("Open a SQLite 3 database file (.db or .sqlite)");
  const sql = argv.at(-1);
  if (!/^\s*(?:SELECT|WITH|VALUES|EXPLAIN)\b/i.test(sql) || sql.includes("\0"))
    throw Error("Enter a single read-only SELECT, WITH, VALUES or EXPLAIN query");
  const sqlite = await glue.t({
    instantiateWasm(imports, receive) {
      const instance = new WebAssembly.Instance(wasm, imports);
      receive(instance, wasm);
      return instance.exports;
    },
  });
  const { capi, oo1 } = sqlite;
  const db = new oo1.DB(":memory:", "c");
  const data = sqlite.wasm.allocFromTypedArray(input.bytes);
  let stmt;
  try {
    // SQLITE_DESERIALIZE_READONLY. This worker owns the allocation until close.
    const n = BigInt(input.bytes.length);
    const rc = capi.sqlite3_deserialize(db.pointer, "main", data, n, n, 4);
    if (rc) throw Error("SQLite could not open this database");
    db.exec("PRAGMA trusted_schema=OFF; PRAGMA query_only=ON; PRAGMA temp_store=MEMORY;");
    capi.sqlite3_limit(db.pointer, capi.SQLITE_LIMIT_LENGTH, 4 * 1024 * 1024);
    const tables = db.selectValues(
      "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name LIMIT 50",
    );
    stmt = db.prepare(sql);
    if (
      !capi.sqlite3_stmt_readonly(stmt.pointer) ||
      capi.sqlite3_sql(stmt.pointer).trim() !== sql.trim()
    )
      throw Error("Only one read-only query is supported");
    const keys = stmt.getColumnNames([]);
    const json = argv.includes("-json");
    if (json && new Set(keys).size !== keys.length) throw Error("Use unique column names for JSON");
    const lines = [];
    let size = 0;
    function append(text) {
      size += encodeText.encode(text).length;
      if (size > maxOutput) throw Error("Result exceeds 16 MiB. Add LIMIT to the query.");
      lines.push(text);
    }
    if (json) append("[");
    else if (argv.includes("-header")) append(keys.map((k) => scalar(k, false)).join(",") + "\r\n");
    let count = 0;
    while (stmt.step()) {
      const row = stmt.get([]);
      if (json)
        append(
          (count ? ",\n" : "") +
            "{" +
            row.map((v, i) => JSON.stringify(keys[i]) + ":" + scalar(v, true)).join(",") +
            "}",
        );
      else append(row.map((v) => scalar(v, false)).join(",") + "\r\n");
      count++;
    }
    if (json) append("]\n");
    return { name: json ? "results.json" : "results.csv", text: lines.join(""), tables, count };
  } finally {
    stmt?.finalize();
    db.close();
    sqlite.wasm.dealloc(data);
  }
}
