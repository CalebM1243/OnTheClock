/** The page-weight check (scripts/page-weight.mjs) and the guide's lazy pictures. */
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

// @ts-expect-error plain .mjs script with no type file
import { pageWeights, referencedFiles, staticImports } from "../scripts/page-weight.mjs";

describe("referencedFiles", () => {
  it("lists scripts, preloads and style sheets, not icons or other sites", () => {
    const html = `<link rel="icon" href="data:image/svg+xml,x"><link rel="manifest" href="../m.json">
      <script type="module" crossorigin src="./assets/a.js"></script>
      <link rel="modulepreload" crossorigin href="./assets/b.js">
      <link rel="stylesheet" href="./assets/c.css"><script src="https://x.test/y.js"></script>`;
    expect(referencedFiles(html)).toEqual(["./assets/a.js", "./assets/b.js", "./assets/c.css"]);
  });
});

describe("staticImports", () => {
  it("follows static imports but not dynamic ones", () => {
    const js = `import{a as b}from"./x.js";import"./y.js";\nconst z=()=>import("./lazy.js");`;
    expect(staticImports(js).sort()).toEqual(["./x.js", "./y.js"]);
  });
});

describe("pageWeights", () => {
  it("counts each file once, with what the script imports, and leaves lazy code out", () => {
    const dist = mkdtempSync(join(tmpdir(), "weight-"));
    mkdirSync(join(dist, "assets"));
    mkdirSync(join(dist, "p"));
    writeFileSync(join(dist, "assets", "shared.js"), "x".repeat(5000));
    writeFileSync(join(dist, "assets", "lazy.js"), "y".repeat(5000));
    writeFileSync(
      join(dist, "assets", "main.js"),
      `import"./shared.js";const l=()=>import("./lazy.js");`,
    );
    writeFileSync(
      join(dist, "p", "index.html"),
      `<script type="module" src="../assets/main.js"></script><link rel="modulepreload" href="../assets/shared.js">`,
    );
    const once = pageWeights(dist).p as number;
    expect(once).toBeGreaterThan(0);
    // The shared file is listed twice (import and preload) but counted once, and the lazy
    // file never: the page weighs far less than the three files together.
    expect(once).toBeLessThan(400);
  });
});

describe("the user guide's pictures", () => {
  it("wait until scrolled to, so the page is not held up by about 950 kB of screenshots", () => {
    const html = readFileSync(resolve("src/dashboard/guide/index.html"), "utf8");
    const images = html.match(/<img\b[^>]*>/g) ?? [];
    expect(images.length).toBeGreaterThan(0);
    for (const image of images) {
      expect(image).toContain('loading="lazy"');
      expect(image).toContain('decoding="async"');
    }
  });
});
