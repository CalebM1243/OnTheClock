/** The packed copies of the built scripts (scripts/packed-plugin.mjs), which the server sends
 * to browsers that take brotli (backend/src/ontheclock/api/packed.py). */
import { mkdtempSync, readdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { brotliDecompressSync, gzipSync } from "node:zlib";

import { describe, expect, it } from "vitest";

import {
  packed,
  PACKED_FROM_BYTES,
  PACKED_SUFFIX,
  packedPlugin,
  packedScripts,
} from "../scripts/packed-plugin.mjs";

/** Code that looks like a built script: words that repeat, as minified code does. */
const script = (lines: number): string =>
  Array.from(
    { length: lines },
    (_, i) => `export function part${i}(a,b){return a.map((x)=>x.points+b.value*${i})}`,
  ).join("\n");

const chunk = (fileName: string, code: string) => ({ type: "chunk", fileName, code });

describe("a packed script", () => {
  it("unpacks to exactly the script, letters outside ASCII included", () => {
    const code = `${script(80)}\nconst words="Opening Handcuff… ½ naïve — 🏈";`;
    expect(brotliDecompressSync(packed(code)).toString("utf8")).toBe(code);
  });

  it("is smaller than the same script under gzip", () => {
    const code = script(400);
    expect(packed(code).length).toBeLessThan(gzipSync(code, { level: 9 }).length);
  });
});

describe("which files of a build get a packed copy", () => {
  const big = script(60);
  const bundle = {
    "assets/league-1.js": chunk("assets/league-1.js", big),
    "assets/tiny-1.js": chunk("assets/tiny-1.js", "export const a=1;"),
    "assets/style-1.css": { type: "asset", fileName: "assets/style-1.css", source: big },
    "index.html": { type: "asset", fileName: "index.html", source: big },
    "assets/worker-1.mjs": chunk("assets/worker-1.mjs", big),
  };

  it("are its scripts of a kilobyte and more, and nothing else", () => {
    expect(Buffer.byteLength(big)).toBeGreaterThanOrEqual(PACKED_FROM_BYTES);
    const made = packedScripts(bundle);
    expect(made.map(([name]) => name)).toEqual([`assets/league-1.js${PACKED_SUFFIX}`]);
    expect(brotliDecompressSync(made[0]![1]).toString("utf8")).toBe(big);
  });

  it("leaves out a copy that came out no smaller", () => {
    // Nothing repeats in it, so packing gains nothing.
    const noise = Array.from({ length: 1400 }, (_, i) =>
      String.fromCharCode(33 + ((i * 7919 + ((i * i) % 89)) % 90)),
    ).join("");
    const made = packedScripts({ "assets/n-1.js": chunk("assets/n-1.js", noise) });
    for (const [, bytes] of made) expect(bytes.length).toBeLessThan(Buffer.byteLength(noise));
  });

  it("are written beside the scripts, once the build has written those", () => {
    const dir = mkdtempSync(join(tmpdir(), "otc-packed-"));
    const plugin = packedPlugin();
    expect(plugin.apply).toBe("build");
    plugin.writeBundle({ dir }, { "league-1.js": chunk("league-1.js", big) });
    expect(readdirSync(dir)).toEqual([`league-1.js${PACKED_SUFFIX}`]);
    expect(brotliDecompressSync(readFileSync(join(dir, "league-1.js.br"))).toString("utf8")).toBe(
      big,
    );
  });
});
