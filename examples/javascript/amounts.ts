// A standalone TypeScript CLI, with no UI code or third-party imports.
import { readFileSync, writeFileSync } from "node:fs";

type Row = { region: string; crates: number };

const [name, , output] = process.argv.slice(2);
const rows: Row[] = JSON.parse(readFileSync(name, "utf8"));
const totals = new Map<string, number>();
for (const { region, crates } of rows) {
  if (typeof region !== "string" || !Number.isSafeInteger(crates)) {
    throw new Error("Each row needs a region and a whole number of crates.");
  }
  totals.set(region, (totals.get(region) ?? 0) + crates);
}
const result = Array.from(totals, ([region, crates]) => ({ region, crates }));
writeFileSync(output, JSON.stringify(result, null, 2) + "\n");
