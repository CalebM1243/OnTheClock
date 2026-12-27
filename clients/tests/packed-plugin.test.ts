/** The scripts are packed beside themselves at build (scripts/packed-plugin.mjs). */
import { mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { brotliDecompressSync } from "node:zlib";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { packScripts } from "../scripts/packed-plugin.mjs";

let folder = "";
beforeEach(() => {
  folder = mkdtempSync(join(tmpdir(), "packed-"));
});
afterEach(() => rmSync(folder, { recursive: true, force: true }));

describe("packScripts", () => {
  it("leaves a smaller file beside each script that unpacks to it, and no other", async () => {
    const script = "export const a = 1;\n".repeat(200);
    writeFileSync(join(folder, "a-1.js"), script);
    writeFileSync(join(folder, "b.css"), "a{}");
    await packScripts(folder);
    expect(readdirSync(folder).sort()).toEqual(["a-1.js", "a-1.js.br", "b.css"]);
    const sent = readFileSync(join(folder, "a-1.js.br"));
    expect(sent.length).toBeLessThan(script.length);
    expect(brotliDecompressSync(sent).toString("utf8")).toBe(script);
  });
});
